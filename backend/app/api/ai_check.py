"""The owner's one-tap test that the AI connection really works (admin only, uses the real key on the server)."""
import base64
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL
from app.api.dependencies import require_roles
from app.core.ai import AIUnavailableError, get_ai_provider
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.core.images import ImageUnavailableError, get_image_provider
from app.models.entities import User

logger = logging.getLogger("jagric.ai")
router = APIRouter(prefix="/ai", tags=["AI check"])

TESTS = (
    ("English answer", "en", "In one short sentence, name one crop that farmers grow in Jigawa State and when it is planted."),
    ("Hausa answer", "ha", "Ina son shawara guda kan yadda zan kula da gero a lokacin damina."),
)


DEADLINE_SECONDS = 45  # Render drops a request after about 100 seconds, so the check must always end well before that
MAX_PREVIEW_BYTES = 1_500_000


def _run_test(provider, language: str, question: str, fallback_model: str) -> dict:
    started = time.monotonic()
    test = {"ok": False, "ms": 0, "model_used": "", "answer": "", "problem": "", "technical": ""}
    try:
        answer = provider.probe(question, language) if hasattr(provider, "probe") else provider.reply(question, [], language)
        test.update(ok=True, answer=answer[:400], model_used=getattr(provider, "used_model", "") or fallback_model)
    except AIUnavailableError as error:
        test.update(problem=str(error), technical=error.detail)
    except Exception as error:  # report it to the owner instead of a blank 500
        logger.exception("AI check failed")
        test.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__)
    test["ms"] = int((time.monotonic() - started) * 1000)
    return test


def _configured(provider: str) -> tuple[bool, str]:
    if provider == "gemini":
        return bool(settings.gemini_api_key), "GEMINI_API_KEY"
    if provider == "anthropic":
        return bool(settings.anthropic_api_key), "ANTHROPIC_API_KEY"
    return provider == "stub", ""


@router.post("/check")
def run_ai_check(http_request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    """Makes two small live calls (English, Hausa) and reports what happened. Never returns a key."""
    provider_name = settings.ai_provider.strip().lower()
    has_key, key_name = _configured(provider_name)
    model = {"gemini": settings.gemini_model, "anthropic": settings.anthropic_model}.get(provider_name, "")
    image_name = settings.image_provider.strip().lower()
    result: dict = {
        "provider": provider_name,
        "model": model,
        "fallback_model": settings.gemini_fallback_model if provider_name == "gemini" else "",
        "key_present": has_key,
        "key_name": key_name,
        "image_provider": image_name,
        "image_key_present": {"gemini": bool(settings.gemini_api_key), "openai": bool(settings.openai_api_key)}.get(image_name, False),
        "tests": [],
        "summary": "",
    }
    if provider_name == "stub":
        result["summary"] = "AI_PROVIDER is still 'stub', so the assistant gives built-in demo answers. In Render, set AI_PROVIDER to gemini and save."
    elif not has_key:
        result["summary"] = f"AI_PROVIDER is '{provider_name}' but {key_name} is empty. Add the key in Render, save, and wait for the redeploy."
    else:
        # Each test gets its own provider object (they remember which model answered) and both run at the same time.
        pool = ThreadPoolExecutor(max_workers=len(TESTS))
        started = time.monotonic()
        futures = [(name, pool.submit(_run_test, get_ai_provider(), language, question, model)) for name, language, question in TESTS]
        for name, future in futures:
            try:
                test = future.result(timeout=max(1.0, DEADLINE_SECONDS - (time.monotonic() - started)))
            except FutureTimeout:
                test = {"ok": False, "ms": DEADLINE_SECONDS * 1000, "model_used": "", "answer": "",
                        "problem": f"No answer within {DEADLINE_SECONDS} seconds.", "technical": "The AI service is too slow or not reachable from the server."}
            result["tests"].append({"name": name, **test})
        pool.shutdown(wait=False)
        passed = sum(1 for t in result["tests"] if t["ok"])
        used = {t["model_used"] for t in result["tests"] if t["ok"]}
        if passed == len(TESTS):
            result["summary"] = "The AI connection works." + (f" It answered with {', '.join(sorted(used))}." if used else "")
            if provider_name == "gemini" and used and settings.gemini_model not in used:
                result["summary"] += f" Note: the main model {settings.gemini_model} was not available to your key, so the backup model answered. Set GEMINI_MODEL to a model your key can use."
        elif passed:
            result["summary"] = "Some tests passed and some failed. See the details below."
        else:
            result["summary"] = "The AI did not answer. See the reason below."
    record_audit(db, action="ai.check_run", entity_type="system", actor_id=user.id, request=http_request,
                 details={"provider": provider_name, "passed": sum(1 for t in result["tests"] if t["ok"]), "of": len(result["tests"])})
    db.commit()
    return result


@router.get("/models")
def list_available_models(http_request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    """Which Gemini models this key may use, so the owner can copy a working name into GEMINI_MODEL or IMAGE_MODEL."""
    provider = get_ai_provider()
    result: dict = {"ok": False, "models": [], "current": settings.gemini_model, "fallback": settings.gemini_fallback_model,
                    "image_model": settings.image_model, "problem": "", "technical": ""}
    if not hasattr(provider, "list_models"):
        result["problem"] = "Models can be listed only when AI_PROVIDER is gemini."
    else:
        try:
            result.update(ok=True, models=provider.list_models())
        except AIUnavailableError as error:
            result.update(problem=str(error), technical=error.detail)
        except Exception as error:
            logger.exception("Model list failed")
            result.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__)
    record_audit(db, action="ai.models_listed", entity_type="system", actor_id=user.id, request=http_request, details={"ok": result["ok"]})
    db.commit()
    return result


@router.post("/check-image")
def run_image_check(http_request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    """Makes one small test picture with the image service and returns it, so the owner can see it works. May cost a little."""
    name = settings.image_provider.strip().lower()
    result: dict = {"image_provider": name, "model": settings.image_model, "ok": False, "ms": 0, "problem": "", "technical": "", "preview": "", "summary": ""}
    key_ok = {"gemini": bool(settings.gemini_api_key), "openai": bool(settings.openai_api_key)}.get(name)
    if name == "none":
        result["summary"] = "AI pictures are off. In Render, set IMAGE_PROVIDER to gemini (or openai) and save. Gemini uses the same GEMINI_API_KEY."
    elif key_ok is None:
        result["summary"] = f"IMAGE_PROVIDER is '{name}', which is not one the app knows. Use gemini or openai."
    elif not key_ok:
        result["summary"] = f"IMAGE_PROVIDER is '{name}' but the key for it is empty. Add the key in Render and save."
    else:
        provider = get_image_provider()
        started = time.monotonic()
        try:
            content, content_type = provider.generate("A simple, clear picture of a small grain store on stilts on a sunny farm in northern Nigeria. No people, no text.", timeout=50.0)
            result.update(ok=True, model=provider.model, bytes=len(content), content_type=content_type)
            if len(content) <= MAX_PREVIEW_BYTES:
                result["preview"] = f"data:{content_type};base64,{base64.b64encode(content).decode()}"
            result["summary"] = "AI pictures work. The test picture is shown below."
        except ImageUnavailableError as error:
            result.update(problem=str(error), technical=error.detail, summary="The image service did not make a picture. See the reason below.")
        except Exception as error:
            logger.exception("AI picture check failed")
            result.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__, summary="The image service did not make a picture. See the reason below.")
        result["ms"] = int((time.monotonic() - started) * 1000)
    record_audit(db, action="ai.image_check_run", entity_type="system", actor_id=user.id, request=http_request,
                 details={"provider": name, "ok": result["ok"]})
    db.commit()
    return result
