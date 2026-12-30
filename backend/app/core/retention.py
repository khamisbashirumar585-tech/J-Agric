"""Clearing data that should not be kept for ever. Today: farmers' saved locations."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.entities import ChatMedia, ChatMessage, CropCase, EmailOutbox, FarmerProfile

logger = logging.getLogger("jagric.retention")
EVERY_SECONDS = 24 * 60 * 60


def purge_old_locations(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Remove saved positions that have not been refreshed for LOCATION_RETENTION_DAYS. The farm profile stays;
    a farmer who comes back is asked to share their location again. Returns how many rows were cleared."""
    days = settings.location_retention_days
    if days <= 0:
        return {"profiles": 0, "reports": 0}
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    profiles = db.execute(
        update(FarmerProfile)
        .where(FarmerProfile.latitude.is_not(None), FarmerProfile.location_updated_at < cutoff)
        .values(latitude=None, longitude=None, location_accuracy_m=None, location_updated_at=None)
    ).rowcount or 0
    reports = db.execute(
        update(CropCase).where(CropCase.latitude.is_not(None), CropCase.created_at < cutoff).values(latitude=None, longitude=None)
    ).rowcount or 0
    db.commit()
    return {"profiles": profiles, "reports": reports}


def purge_chat_media(db: Session, now: datetime | None = None) -> int:
    """Remove old pictures, voice notes and videos from the chat (the messages stay, marked as expired)."""
    days = settings.chat_media_retention_days
    if days <= 0:
        return 0
    when = now or datetime.now(timezone.utc)
    old = select(ChatMessage.id).where(
        ChatMessage.media_type.is_not(None), ChatMessage.media_expired_at.is_(None), ChatMessage.created_at < when - timedelta(days=days)
    )
    ids = list(db.scalars(old).all())
    if not ids:
        return 0
    db.execute(delete(ChatMedia).where(ChatMedia.message_id.in_(ids)))
    db.execute(update(ChatMessage).where(ChatMessage.id.in_(ids)).values(media_expired_at=when))
    db.commit()
    return len(ids)


def purge_email_outbox(db: Session, now: datetime | None = None) -> int:
    """Forget email records (which hold addresses and message text) 30 days after they were handled."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=30)
    count = db.execute(delete(EmailOutbox).where(EmailOutbox.status != "pending", EmailOutbox.created_at < cutoff)).rowcount or 0
    db.commit()
    return count


def run_purge() -> None:
    try:
        with SessionLocal() as db:
            media, mail = purge_chat_media(db), purge_email_outbox(db)
            if media or mail:
                logger.info("Removed %s old chat files and %s old email records", media, mail)
    except Exception:
        logger.exception("Could not clear old chat files and email records")
    try:
        with SessionLocal() as db:
            cleared = purge_old_locations(db)
        if cleared["profiles"] or cleared["reports"]:
            logger.info("Cleared %s old farmer locations and %s old report locations", cleared["profiles"], cleared["reports"])
    except Exception:  # never stop the site because cleanup failed (for example before the migrations ran)
        logger.exception("Could not clear old locations")


async def purge_forever() -> None:
    while True:
        await asyncio.to_thread(run_purge)
        await asyncio.sleep(EVERY_SECONDS)
