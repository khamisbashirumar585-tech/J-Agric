from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import settings
from app.models.entities import AuditLog, User


def use_ai_tool(db: Session, user: User, action: str, request: Request, details: dict | None = None) -> None:
    """Enforce the per-user daily limit for AI tools and record the use (committed by the caller)."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    used = db.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.actor_id == user.id,
            AuditLog.action.like("ai.%"),
            AuditLog.created_at >= since,
        )
    ) or 0
    if used >= settings.ai_daily_tool_limit:
        raise HTTPException(
            status_code=429,
            detail="You have reached today's limit for the AI tools. Please try again tomorrow.",
        )
    record_audit(db, action=action, entity_type="ai_tool", actor_id=user.id, request=request, details=details)
