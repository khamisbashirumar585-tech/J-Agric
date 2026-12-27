"""AI-generated pictures of storage designs."""
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.ai_quota import use_ai_tool
from app.core.config import settings
from app.core.crops import CROPS
from app.core.database import get_db
from app.core.images import ImageUnavailableError, get_image_provider, storage_prompt
from app.core.storage_design import build_design
from app.models.entities import AuditLog, GeneratedImage, User

logger = logging.getLogger("jagric.ai.images")
router = APIRouter(prefix="/ai", tags=["AI pictures"])

NOT_CONNECTED = "Pictures are not switched on yet. The site owner must connect an image service."


class StorageImageRequest(BaseModel):
    crop_key: str
    quantity_kg: int = Field(ge=50, le=500000)
    budget: Literal["low", "medium", "high"] = "low"
    power: Literal["none", "solar", "grid"] = "none"
    materials: list[str] = Field(default_factory=list, max_length=12)


@router.get("/images/status")
def image_status(current_user: User = Depends(get_current_user)) -> dict:
    provider = get_image_provider()
    return {"available": provider is not None, "provider": provider.name if provider else None}


@router.post("/storage-design/image")
def storage_design_image(
    payload: StorageImageRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    crop = CROPS.get(payload.crop_key)
    if crop is None:
        raise HTTPException(status_code=422, detail=f"Unknown crop: {payload.crop_key}.")
    provider = get_image_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail=NOT_CONNECTED)

    materials = [m.strip()[:40] for m in payload.materials if m.strip()]
    design = build_design(crop, payload.quantity_kg, payload.budget, payload.power, materials).as_dict()
    prompt = storage_prompt(crop.name, payload.quantity_kg, design, materials, payload.power)
    digest = hashlib.sha256(prompt.encode()).hexdigest()

    existing = db.scalar(select(GeneratedImage.id).where(GeneratedImage.user_id == current_user.id, GeneratedImage.prompt_hash == digest))
    if existing is not None:  # the same design again costs nothing
        return {"image_id": str(existing), "url": f"/ai/images/{existing}", "cached": True, "provider": provider.name}

    since = datetime.now(timezone.utc) - timedelta(hours=24)
    made_today = db.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.actor_id == current_user.id, AuditLog.action == "ai.storage_image", AuditLog.created_at >= since
        )
    ) or 0
    if made_today >= settings.ai_daily_image_limit:
        raise HTTPException(status_code=429, detail="You have reached today's limit for AI pictures. Please try again tomorrow.")
    use_ai_tool(db, current_user, "ai.storage_image", request, {"crop": crop.key, "type": design["type"]})

    try:
        content, content_type = provider.generate(prompt)
    except ImageUnavailableError as error:
        db.rollback()  # a failed attempt is not counted against the farmer
        raise HTTPException(status_code=503, detail=str(error))

    record = GeneratedImage(
        user_id=current_user.id, prompt_hash=digest, prompt=prompt, content=content,
        content_type=content_type, provider=provider.name, model=provider.model,
    )
    db.add(record)
    db.commit()
    return {"image_id": str(record.id), "url": f"/ai/images/{record.id}", "cached": False, "provider": provider.name}


@router.get("/images/{image_id}")
def get_image(image_id: UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> Response:
    record = db.get(GeneratedImage, image_id)
    if record is None or record.user_id != current_user.id or not record.content:
        raise HTTPException(status_code=404, detail="Picture not found.")
    return Response(
        content=record.content,
        media_type=record.content_type,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )
