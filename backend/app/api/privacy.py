"""What the privacy notice page needs, so its numbers always match how the service is set up."""
from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(prefix="/privacy", tags=["Privacy"])


@router.get("/info")
def privacy_info() -> dict:
    return {
        "version": settings.privacy_version,
        "operator": settings.privacy_operator.strip(),
        "contact": settings.privacy_contact.strip(),
        "location_retention_days": settings.location_retention_days,
        "outbreak_window_days": settings.outbreak_window_days,
        "ai_provider": settings.ai_provider.strip().lower(),
        "image_provider": settings.image_provider.strip().lower(),
        "email_provider": settings.email_provider.strip().lower(),
        "chat_media_retention_days": settings.chat_media_retention_days,
    }
