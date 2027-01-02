"""Hausa wording chosen by reviewers.

The app ships with Hausa text written by an AI. A Hausa speaker on the state team can correct a line here, or mark
it as checked. The public list is small, plain text and safe to fetch before signing in. Only state-level staff
can change it, and each change is written to the audit log.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL
from app.api.dependencies import require_roles
from app.core.audit import record_audit
from app.core.database import get_db
from app.models.entities import TranslationOverride, User

router = APIRouter(prefix="/i18n", tags=["i18n"])

MAX_ROWS = 3000
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(value: str) -> str:
    return CONTROL.sub("", value).strip()


class OverrideIn(BaseModel):
    english: str = Field(min_length=1, max_length=800)
    hausa: str = Field(min_length=1, max_length=1200)
    reviewed: bool = True


class OverrideKey(BaseModel):
    english: str = Field(min_length=1, max_length=800)


@router.get("/hausa")
def public_overrides(response: Response, db: Session = Depends(get_db)) -> dict:
    """Every corrected line, as {english: hausa}. Open to everyone: it holds interface text only."""
    response.headers["Cache-Control"] = "public, max-age=60"
    rows = db.execute(select(TranslationOverride.english, TranslationOverride.hausa)).all()
    return {"overrides": {english: hausa for english, hausa in rows}}


@router.get("/hausa/rows")
def review_rows(db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    rows = db.scalars(select(TranslationOverride).order_by(TranslationOverride.english)).all()
    return {
        "rows": [
            {"english": r.english, "hausa": r.hausa, "reviewed": r.reviewed, "updated_at": r.updated_at.isoformat() if r.updated_at else None}
            for r in rows
        ],
        "reviewed": sum(1 for r in rows if r.reviewed),
    }


@router.put("/hausa")
def save_override(payload: OverrideIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    english, hausa = _clean(payload.english), _clean(payload.hausa)
    if not english or not hausa:
        raise HTTPException(status_code=422, detail="Write the Hausa text before saving.")
    row = db.scalar(select(TranslationOverride).where(TranslationOverride.english == english))
    if row is None:
        if db.scalar(select(func.count()).select_from(TranslationOverride)) >= MAX_ROWS:
            raise HTTPException(status_code=409, detail="There are too many saved lines. Remove some you no longer need.")
        row = TranslationOverride(english=english, hausa=hausa, reviewed=payload.reviewed, updated_by_id=user.id)
        db.add(row)
    else:
        row.hausa, row.reviewed, row.updated_by_id = hausa, payload.reviewed, user.id
    record_audit(db, action="i18n.hausa_save", entity_type="translation", actor_id=user.id, request=request,
                 details={"english": english[:120], "reviewed": payload.reviewed})
    db.commit()
    return {"english": english, "hausa": hausa, "reviewed": row.reviewed}


@router.post("/hausa/remove")
def remove_override(payload: OverrideKey, request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*STATE_LEVEL))) -> dict:
    """Go back to the text built into the app."""
    english = _clean(payload.english)
    row = db.scalar(select(TranslationOverride).where(TranslationOverride.english == english))
    if row is None:
        raise HTTPException(status_code=404, detail="That line has no saved wording.")
    db.delete(row)
    record_audit(db, action="i18n.hausa_remove", entity_type="translation", actor_id=user.id, request=request, details={"english": english[:120]})
    db.commit()
    return {"removed": True}
