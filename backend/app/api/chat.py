"""Community chat: a general room for everyone and one room per Local Government Area.

Who may enter a room
- General: every signed-in person.
- An LGA room: farmers registered in that LGA, and the extension officers and LGA administrator of that LGA.
  State-level staff may enter every room.
Phone numbers and NINs are never shown here; people appear by the name they registered with.
"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.access import STATE_LEVEL, officer_profile
from app.api.dependencies import get_current_user
from app.core.audit import record_audit
from app.core.config import settings
from app.core.database import get_db
from app.core.images import shrink_photo
from app.models.entities import (
    ChatMedia,
    ChatMessage,
    ChatRead,
    ChatReport,
    FarmerProfile,
    LocalGovernmentArea,
    User,
    UserRole,
)

router = APIRouter(prefix="/chat", tags=["community chat"])

GENERAL = "general"
MAX_TEXT = 2000
ROLE_LABEL = {
    UserRole.FARMER: "Farmer",
    UserRole.EXTENSION_OFFICER: "Extension officer",
    UserRole.LGA_ADMIN: "LGA administrator",
    UserRole.STATE_ADMIN: "State administrator",
    UserRole.SUPER_ADMIN: "Administrator",
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


# -- rooms and who may use them ------------------------------------------------------------------------------------

def lga_of(db: Session, user: User) -> UUID | None:
    """The LGA a person belongs to: where a farmer lives, where an officer works, what an LGA administrator manages."""
    if user.role == UserRole.FARMER:
        return db.scalar(select(FarmerProfile.lga_id).where(FarmerProfile.user_id == user.id))
    if user.role == UserRole.EXTENSION_OFFICER:
        officer = officer_profile(db, user)
        return officer.lga_id if officer else None
    if user.role == UserRole.LGA_ADMIN:
        return user.managed_lga_id
    return None


class Room:
    def __init__(self, key: str, name: str, lga_id: UUID | None, can_moderate: bool) -> None:
        self.key, self.name, self.lga_id, self.can_moderate = key, name, lga_id, can_moderate


def lga_key(lga_id: UUID) -> str:
    return f"lga:{lga_id}"


def open_room(db: Session, user: User, key: str) -> Room:
    """Return the room if this person may be in it, or raise 403 / 404."""
    state_level = user.role in STATE_LEVEL
    if key == GENERAL:
        return Room(GENERAL, "General: everyone in Jigawa", None, state_level)
    if not key.startswith("lga:"):
        raise HTTPException(status_code=404, detail="We could not find that chat room.")
    try:
        lga_id = UUID(key.removeprefix("lga:"))
    except ValueError:
        raise HTTPException(status_code=404, detail="We could not find that chat room.")
    lga = db.get(LocalGovernmentArea, lga_id)
    if lga is None:
        raise HTTPException(status_code=404, detail="We could not find that chat room.")
    if not state_level and lga_of(db, user) != lga_id:
        raise HTTPException(status_code=403, detail="This chat room is for the people of that local government area.")
    moderates = state_level or user.role in {UserRole.LGA_ADMIN, UserRole.EXTENSION_OFFICER}
    return Room(key, f"{lga.name} LGA", lga_id, moderates)


def muted_until(user: User) -> datetime | None:
    until = aware(user.chat_muted_until)
    return until if until and until > now_utc() else None


def require_can_post(user: User) -> None:
    until = muted_until(user)
    if until:
        raise HTTPException(status_code=403, detail="You cannot post in the community chat right now. Please contact your local government office.")


# -- how a message is shown ----------------------------------------------------------------------------------------

class SenderView(BaseModel):
    id: str
    name: str
    role: str
    is_staff: bool


class MediaView(BaseModel):
    type: str
    size: int
    duration_s: int | None = None
    expired: bool = False


class MessageView(BaseModel):
    id: str
    room: str
    kind: str
    body: str | None
    sender: SenderView
    mine: bool
    created_at: datetime
    deleted: bool = False
    is_announcement: bool = False
    media: MediaView | None = None
    report_count: int = 0  # only moderators see this
    reported_by_me: bool = False


def views(db: Session, user: User, room: Room, messages: list[ChatMessage]) -> list[MessageView]:
    if not messages:
        return []
    ids = [message.id for message in messages]
    senders = {
        row.id: row for row in db.execute(select(User.id, User.full_name, User.role).where(User.id.in_({m.sender_id for m in messages}))).all()
    }
    counts: dict[UUID, int] = {}
    if room.can_moderate:
        counts = dict(db.execute(select(ChatReport.message_id, func.count()).where(ChatReport.message_id.in_(ids)).group_by(ChatReport.message_id)).all())
    mine_reported = set(db.scalars(select(ChatReport.message_id).where(ChatReport.message_id.in_(ids), ChatReport.reporter_id == user.id)).all())
    out: list[MessageView] = []
    for message in messages:
        who = senders.get(message.sender_id)
        role = who.role if who else UserRole.FARMER
        deleted = message.deleted_at is not None
        out.append(MessageView(
            id=str(message.id),
            room=message.room_key,
            kind=message.kind,
            body=None if deleted else message.body,
            sender=SenderView(id=str(message.sender_id), name=who.full_name if who else "Former member", role=ROLE_LABEL[role], is_staff=role != UserRole.FARMER),
            mine=message.sender_id == user.id,
            created_at=message.created_at,
            deleted=deleted,
            is_announcement=message.is_announcement,
            media=None if deleted or message.media_type is None else MediaView(
                type=message.media_type, size=message.media_size or 0, duration_s=message.duration_s, expired=message.media_expired_at is not None,
            ),
            report_count=counts.get(message.id, 0),
            reported_by_me=message.id in mine_reported,
        ))
    return out


def mark_read(db: Session, user: User, key: str) -> None:
    row = db.get(ChatRead, (user.id, key))
    if row is None:
        db.add(ChatRead(user_id=user.id, room_key=key, last_read_at=now_utc()))
    else:
        row.last_read_at = now_utc()


def unread_by_room(db: Session, user: User, keys: list[str]) -> dict[str, int]:
    """New messages from other people since the person last opened each room (one query for all rooms)."""
    if not keys:
        return {}
    since_joined = aware(user.created_at) or now_utc()
    rows = db.execute(
        select(ChatMessage.room_key, func.count(ChatMessage.id))
        .outerjoin(ChatRead, and_(ChatRead.user_id == user.id, ChatRead.room_key == ChatMessage.room_key))
        .where(
            ChatMessage.room_key.in_(keys),
            ChatMessage.deleted_at.is_(None),
            ChatMessage.sender_id != user.id,
            ChatMessage.created_at > func.coalesce(ChatRead.last_read_at, since_joined),
        )
        .group_by(ChatMessage.room_key)
    ).all()
    return {key: count for key, count in rows}


def my_rooms(db: Session, user: User) -> tuple[list[Room], bool]:
    """The rooms this person can enter, and whether an LGA room is missing only because they have no farm profile yet."""
    rooms = [open_room(db, user, GENERAL)]
    if user.role in STATE_LEVEL:
        for lga in db.scalars(select(LocalGovernmentArea).where(LocalGovernmentArea.is_active.is_(True)).order_by(LocalGovernmentArea.name)).all():
            rooms.append(Room(lga_key(lga.id), f"{lga.name} LGA", lga.id, True))
        return rooms, False
    lga_id = lga_of(db, user)
    if lga_id is None:
        return rooms, user.role == UserRole.FARMER
    rooms.append(open_room(db, user, lga_key(lga_id)))
    return rooms, False


class RoomView(BaseModel):
    key: str
    name: str
    kind: str
    unread: int
    can_moderate: bool


class RoomsResponse(BaseModel):
    rooms: list[RoomView]
    needs_profile: bool
    muted: bool
    limits: dict[str, int]


@router.get("/rooms", response_model=RoomsResponse)
def list_rooms(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> RoomsResponse:
    rooms, needs_profile = my_rooms(db, user)
    unread = unread_by_room(db, user, [room.key for room in rooms])
    return RoomsResponse(
        rooms=[RoomView(key=r.key, name=r.name, kind="general" if r.key == GENERAL else "lga", unread=unread.get(r.key, 0), can_moderate=r.can_moderate) for r in rooms],
        needs_profile=needs_profile,
        muted=muted_until(user) is not None,
        limits={"voice_bytes": settings.chat_voice_max_bytes, "video_bytes": settings.chat_video_max_bytes, "photo_bytes": settings.chat_photo_max_bytes, "text": MAX_TEXT},
    )


@router.get("/unread/count")
def unread_count(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, int]:
    rooms, _ = my_rooms(db, user)
    return {"count": sum(unread_by_room(db, user, [room.key for room in rooms]).values())}


# -- reading -------------------------------------------------------------------------------------------------------

class MessagesResponse(BaseModel):
    room: RoomView
    messages: list[MessageView]
    has_more: bool
    server_time: datetime


@router.get("/rooms/{room_key}/messages", response_model=MessagesResponse)
def read_messages(
    room_key: str,
    since: datetime | None = Query(default=None, description="Only messages made or deleted after this time (for polling)."),
    before: datetime | None = Query(default=None, description="Older messages than this time (for scrolling back)."),
    limit: int = Query(default=40, ge=1, le=100),
    seen: bool = Query(default=False, description="The person is looking at the room now: count it as read."),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessagesResponse:
    room = open_room(db, user, room_key)
    query = select(ChatMessage).where(ChatMessage.room_key == room.key)
    has_more = False
    if since is not None:
        since = aware(since)
        rows = db.scalars(
            query.where((ChatMessage.created_at > since) | (ChatMessage.deleted_at > since)).order_by(ChatMessage.created_at, ChatMessage.id).limit(200)
        ).all()
    else:
        if before is not None:
            query = query.where(ChatMessage.created_at < aware(before))
        newest_first = db.scalars(query.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit + 1)).all()
        has_more = len(newest_first) > limit
        rows = list(reversed(newest_first[:limit]))
    if seen:
        mark_read(db, user, room.key)
        db.commit()
    unread = 0
    return MessagesResponse(
        room=RoomView(key=room.key, name=room.name, kind="general" if room.key == GENERAL else "lga", unread=unread, can_moderate=room.can_moderate),
        messages=views(db, user, room, list(rows)),
        has_more=has_more,
        server_time=now_utc(),
    )


# -- writing -------------------------------------------------------------------------------------------------------

def check_pace(db: Session, user: User, media: bool) -> None:
    now = now_utc()
    recent = db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.sender_id == user.id, ChatMessage.created_at > now - timedelta(minutes=1))) or 0
    if recent >= settings.chat_messages_per_minute:
        raise HTTPException(status_code=429, detail="You are sending messages very fast. Please wait a minute.")
    if media:
        today = db.scalar(
            select(func.count(ChatMessage.id)).where(ChatMessage.sender_id == user.id, ChatMessage.kind != "text", ChatMessage.created_at > now - timedelta(days=1))
        ) or 0
        if today >= settings.chat_media_per_day:
            raise HTTPException(status_code=429, detail="You have sent many pictures, voice notes and videos today. Please try again tomorrow.")


def add_message(db: Session, user: User, room: Room, *, kind: str, body: str | None, announcement: bool = False) -> ChatMessage:
    message = ChatMessage(room_key=room.key, sender_id=user.id, kind=kind, body=body, is_announcement=announcement, created_at=now_utc())
    db.add(message)
    db.flush()
    return message


class TextMessage(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_TEXT)


@router.post("/rooms/{room_key}/messages", response_model=MessageView, status_code=201)
def send_text(room_key: str, request: TextMessage, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> MessageView:
    room = open_room(db, user, room_key)
    require_can_post(user)
    body = request.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="Write a message first.")
    check_pace(db, user, media=False)
    message = add_message(db, user, room, kind="text", body=body)
    mark_read(db, user, room.key)
    db.commit()
    db.refresh(message)
    return views(db, user, room, [message])[0]


def sniff_audio(raw: bytes) -> str | None:
    """Which audio format the bytes really are, whatever the file was called. None if it is not audio we accept."""
    if raw[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if raw[:4] == b"OggS":
        return "audio/ogg"
    if raw[4:8] == b"ftyp":
        return "audio/mp4"
    if raw[:3] == b"ID3" or (len(raw) > 1 and raw[0] == 0xFF and raw[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        return "audio/wav"
    return None


def sniff_video(raw: bytes) -> str | None:
    if raw[4:8] == b"ftyp":
        return "video/quicktime" if raw[8:12] == b"qt  " else "video/mp4"
    if raw[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    return None


def read_limited(upload: UploadFile, limit: int, what: str) -> bytes:
    raw = upload.file.read(limit + 1)
    if not raw:
        raise HTTPException(status_code=422, detail=f"The {what} was empty. Please try again.")
    if len(raw) > limit:
        raise HTTPException(status_code=413, detail=f"That {what} is too large. The limit is {limit // (1024 * 1024)} MB. Record a shorter one.")
    return raw


@router.post("/rooms/{room_key}/media", response_model=MessageView, status_code=201)
def send_media(
    room_key: str,
    kind: str = Form(...),
    file: UploadFile = File(...),
    caption: str = Form(default=""),
    duration: int = Form(default=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageView:
    room = open_room(db, user, room_key)
    require_can_post(user)
    if kind not in {"voice", "photo", "video"}:
        raise HTTPException(status_code=422, detail="Choose voice, photo or video.")
    caption = caption.strip()[:500]
    check_pace(db, user, media=True)
    if kind == "photo":
        raw = read_limited(file, settings.chat_photo_max_bytes, "photo")
        try:
            content, media_type = shrink_photo(raw)
        except ValueError as error:
            raise HTTPException(status_code=415, detail=str(error))
    elif kind == "voice":
        content = read_limited(file, settings.chat_voice_max_bytes, "voice note")
        media_type = sniff_audio(content)
        if media_type is None:
            raise HTTPException(status_code=415, detail="That is not a voice recording we can use. Please record it again.")
    else:
        content = read_limited(file, settings.chat_video_max_bytes, "video")
        media_type = sniff_video(content)
        if media_type is None:
            raise HTTPException(status_code=415, detail="That video type is not supported. Please record it again with your phone camera.")
    message = add_message(db, user, room, kind=kind, body=caption or None)
    message.media_type, message.media_size = media_type, len(content)
    message.duration_s = max(0, min(duration, 600)) if kind == "voice" else None
    db.add(ChatMedia(message_id=message.id, content=content))
    mark_read(db, user, room.key)
    db.commit()
    db.refresh(message)
    return views(db, user, room, [message])[0]


@router.get("/media/{message_id}")
def get_media(message_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    message = db.get(ChatMessage, message_id)
    if message is None or message.media_type is None:
        raise HTTPException(status_code=404, detail="We could not find that file.")
    open_room(db, user, message.room_key)  # the same rule as reading the room
    if message.deleted_at is not None or message.media_expired_at is not None:
        raise HTTPException(status_code=410, detail="This file is no longer available.")
    media = db.get(ChatMedia, message.id)
    if media is None:
        raise HTTPException(status_code=410, detail="This file is no longer available.")
    return Response(
        content=media.content,
        media_type=message.media_type,
        headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": "inline"},
    )


# -- keeping the rooms safe ----------------------------------------------------------------------------------------

@router.delete("/messages/{message_id}")
def delete_message(message_id: UUID, http_request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, bool]:
    message = db.get(ChatMessage, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="We could not find that message.")
    room = open_room(db, user, message.room_key)
    own = message.sender_id == user.id
    if not own and not room.can_moderate:
        raise HTTPException(status_code=403, detail="You can only remove your own messages.")
    if message.deleted_at is None:
        message.deleted_at, message.deleted_by_id, message.body = now_utc(), user.id, None
        media = db.get(ChatMedia, message.id)
        if media is not None:
            db.delete(media)
        if not own:
            record_audit(db, action="chat.message_removed", entity_type="chat_message", actor_id=user.id, entity_id=message.id, request=http_request, details={"room": message.room_key})
        db.commit()
    return {"deleted": True}


class ReportRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


@router.post("/messages/{message_id}/report")
def report_message(message_id: UUID, request: ReportRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, bool]:
    message = db.get(ChatMessage, message_id)
    if message is None or message.deleted_at is not None:
        raise HTTPException(status_code=404, detail="We could not find that message.")
    open_room(db, user, message.room_key)
    if message.sender_id == user.id:
        raise HTTPException(status_code=422, detail="This is your own message. You can remove it instead.")
    if db.scalar(select(ChatReport.id).where(ChatReport.message_id == message.id, ChatReport.reporter_id == user.id)) is None:
        db.add(ChatReport(message_id=message.id, reporter_id=user.id, reason=(request.reason or "").strip() or None))
        db.commit()
    return {"reported": True}


class MuteRequest(BaseModel):
    room: str
    hours: int = Field(ge=0, le=24 * 365)  # 0 lets the person post again


@router.post("/users/{user_id}/mute")
def mute_member(user_id: UUID, request: MuteRequest, http_request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, str | None]:
    room = open_room(db, user, request.room)
    if not room.can_moderate:
        raise HTTPException(status_code=403, detail="Only staff of this area can stop someone posting.")
    target = db.get(User, user_id)
    if target is None or target.role != UserRole.FARMER:
        raise HTTPException(status_code=422, detail="Only farmers can be muted.")
    if room.lga_id is not None and lga_of(db, target) != room.lga_id:
        raise HTTPException(status_code=403, detail="That person is not in this area.")
    target.chat_muted_until = now_utc() + timedelta(hours=request.hours) if request.hours else None
    record_audit(db, action="chat.member_muted" if request.hours else "chat.member_unmuted", entity_type="user", actor_id=user.id, entity_id=target.id, request=http_request, details={"hours": request.hours, "room": room.key})
    db.commit()
    return {"muted_until": target.chat_muted_until.isoformat() if target.chat_muted_until else None}


def post_announcement(db: Session, sender: User, room_key: str, text: str) -> None:
    """Put a staff announcement at the top of a room (the caller has already checked the sender may announce there)."""
    room = open_room(db, sender, room_key)
    add_message(db, sender, room, kind="text", body=text, announcement=True)
