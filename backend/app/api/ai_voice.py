"""AI voice: read a text aloud (English or Hausa) and the owner's test for it."""
import base64
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL
from app.api.dependencies import get_current_user, require_roles
from app.core import voice
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import AuditLog, User

logger = logging.getLogger("jagric.voice")
router = APIRouter(prefix="/ai", tags=["AI voice"])

TEST_TEXT = "Sannu, ni ne mai taimakon J-AGRIC AI. Ina karanta maka wannan a cikin Hausa."


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    language: Literal["en", "ha"] = "en"


@router.get("/voice/status")
def voice_status(current_user: User = Depends(get_current_user)) -> dict:
    return {"available": voice.voice_enabled()}


def _used_today(db: Session, user: User) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    return db.scalar(select(func.count(AuditLog.id)).where(AuditLog.actor_id == user.id, AuditLog.action == "ai.speak", AuditLog.created_at >= since)) or 0


@router.post("/speak")
def speak(payload: SpeakRequest, request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> Response:
    if not voice.voice_enabled():
        raise HTTPException(status_code=503, detail="The voice is not switched on yet.")
    text = voice.clean_text(payload.text)
    if not text:
        raise HTTPException(status_code=422, detail="There is nothing to read aloud.")
    audio = voice.cached(voice.cache_key(text, payload.language))
    if audio is None:
        if _used_today(db, current_user) >= settings.tts_daily_limit:
            raise HTTPException(status_code=429, detail="You have reached today's limit for the spoken voice. You can still use your phone's own voice, or try again tomorrow.")
        try:
            audio, model = voice.synthesize(text, payload.language)
        except voice.VoiceUnavailableError as error:
            logger.warning("Voice failed: %s", error.detail)
            status = 429 if "busy" in str(error) else 503
            raise HTTPException(status_code=status, detail=str(error)) from error
        record_audit(db, action="ai.speak", entity_type="ai_tool", actor_id=current_user.id, request=request, details={"language": payload.language, "chars": len(text), "model": model})
        db.commit()
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/check-voice")
def run_voice_check(http_request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    """Speaks one short Hausa sentence and returns it so the owner can press play. May use a little of the voice allowance."""
    result: dict = {"enabled": voice.voice_enabled(), "provider": settings.tts_provider, "models": voice.models(), "voice": settings.tts_voice,
                    "ok": False, "ms": 0, "model_used": "", "problem": "", "technical": "", "preview": "", "summary": ""}
    if settings.tts_provider.strip().lower() == "none":
        result["summary"] = "The AI voice is off. In Render, remove TTS_PROVIDER or set it to auto, and save."
    elif not settings.gemini_api_key:
        result["summary"] = "The AI voice uses GEMINI_API_KEY, which is empty. Add the key in Render and save."
    else:
        started = time.monotonic()
        voice.clear_cache()  # a real call, not a remembered one
        try:
            audio, model = voice.synthesize(TEST_TEXT, "ha", timeout=50.0)
            result.update(ok=True, model_used=model, bytes=len(audio), summary="The AI voice works. Press play to hear a Hausa sentence.")
            if len(audio) <= 2_500_000:
                result["preview"] = f"data:audio/wav;base64,{base64.b64encode(audio).decode()}"
        except voice.VoiceUnavailableError as error:
            result.update(problem=str(error), technical=error.detail, summary="The AI voice did not make any sound. See the reason below.")
        except Exception as error:
            logger.exception("Voice check failed")
            result.update(problem="The test hit an unexpected error.", technical=error.__class__.__name__, summary="The AI voice did not make any sound. See the reason below.")
        result["ms"] = int((time.monotonic() - started) * 1000)
    record_audit(db, action="ai.voice_check_run", entity_type="system", actor_id=user.id, request=http_request, details={"ok": result["ok"]})
    db.commit()
    return result
