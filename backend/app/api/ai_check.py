"""The owner's one-tap test that the AI connection really works (admin only, uses the real key on the server)."""
import logging
import time

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL
from app.api.dependencies import require_roles
from app.core.ai import AIUnavailableError, get_ai_provider
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import User

logger = logging.getLogger("jagric.ai")
router = APIRouter(prefix="/ai", tags=["AI check"])

TESTS = (
    ("English answer", "en", "In one short sentence, name one crop that farmers grow in Jigawa State and when it is planted."),
    ("Hausa answer", "ha", "Ina son shawara guda kan yadda zan kula da gero a lokacin damina."),
)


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
        provider = get_ai_provider()
        for name, language, question in TESTS:
            started = time.monotonic()
            test = {"name": name, "ok": False, "ms": 0, "model_used": "", "answer": "", "problem": "", "technical": ""}
            try:
                answer = provider.reply(question, [], language)
                test.update(ok=True, answer=answer[:400], model_used=getattr(provider, "used_model", "") or model)
            except AIUnavailableError as error:
                test.update(problem=str(error), technical=error.detail)
            except Exception as error:  # report it to the owner instead of a blank 500
                logger.exception("AI check failed")
                test.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__)
            test["ms"] = int((time.monotonic() - started) * 1000)
            result["tests"].append(test)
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
