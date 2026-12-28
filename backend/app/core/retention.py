"""Clearing data that should not be kept for ever. Today: farmers' saved locations."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.entities import CropCase, FarmerProfile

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


def run_purge() -> None:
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
