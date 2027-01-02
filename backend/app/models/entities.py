import uuid
from datetime import date, datetime
from enum import Enum

from sqlalchemy import Boolean, Date, DateTime, Enum as SqlEnum, Float, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class UserRole(str, Enum):
    FARMER = "farmer"
    EXTENSION_OFFICER = "extension_officer"
    LGA_ADMIN = "lga_admin"
    STATE_ADMIN = "state_admin"
    SUPER_ADMIN = "super_admin"


class ComplaintStatus(str, Enum):
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    ASSIGNED = "assigned"
    INVESTIGATION_IN_PROGRESS = "investigation_in_progress"
    ACTION_REQUIRED = "action_required"
    RESOLVED = "resolved"
    REJECTED = "rejected"


class ProgrammeStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class User(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "users"

    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(SqlEnum(UserRole, name="user_role"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True)
    managed_lga_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("local_government_areas.id"),
        index=True,
        nullable=True,
    )
    # The privacy notice this person agreed to, and when.
    privacy_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    privacy_version: Mapped[str | None] = mapped_column(String(20))
    # Email notices: only sent to an address the person has confirmed, and never after they opt out.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_opt_out: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    # Community chat: set by a moderator to stop someone posting until this time.
    chat_muted_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    farmer_profile: Mapped["FarmerProfile | None"] = relationship(back_populates="user")
    extension_officer_profile: Mapped["ExtensionOfficer | None"] = relationship(back_populates="user")


class LocalGovernmentArea(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "local_government_areas"

    name: Mapped[str] = mapped_column(String(100), unique=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    wards: Mapped[list["Ward"]] = relationship(back_populates="lga")
    farmer_profiles: Mapped[list["FarmerProfile"]] = relationship(back_populates="lga")


class Ward(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "wards"

    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))

    lga: Mapped["LocalGovernmentArea"] = relationship(back_populates="wards")
    farmer_profiles: Mapped[list["FarmerProfile"]] = relationship(back_populates="ward")

    __table_args__ = (Index("ix_wards_lga_name", "lga_id", "name", unique=True),)


class FarmerProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "farmer_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    farmer_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    ward_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wards.id"), index=True)
    community: Mapped[str] = mapped_column(String(150))
    gender: Mapped[str | None] = mapped_column(String(20))
    farm_location: Mapped[str | None] = mapped_column(String(255))
    farming_type: Mapped[str] = mapped_column(String(100))
    farm_size: Mapped[str | None] = mapped_column(String(50))
    primary_crops: Mapped[str | None] = mapped_column(String(255))
    profile_photo_url: Mapped[str | None] = mapped_column(String(500))
    # Where the farmer last shared their location from (phone GPS or network). Latest only, not a history.
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    location_accuracy_m: Mapped[float | None] = mapped_column(Float)
    location_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="farmer_profile")
    lga: Mapped["LocalGovernmentArea"] = relationship(back_populates="farmer_profiles")
    ward: Mapped["Ward"] = relationship(back_populates="farmer_profiles")


class ExtensionOfficer(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "extension_officers"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    employee_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    department: Mapped[str | None] = mapped_column(String(150))

    user: Mapped["User"] = relationship(back_populates="extension_officer_profile")


class Complaint(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "complaints"

    tracking_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    farmer_profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farmer_profiles.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100), index=True)
    description: Mapped[str] = mapped_column(Text)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    ward_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("wards.id"))
    community: Mapped[str | None] = mapped_column(String(150))
    location: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ComplaintStatus] = mapped_column(
        SqlEnum(ComplaintStatus, name="complaint_status"),
        default=ComplaintStatus.SUBMITTED,
        index=True,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_complaints_lga_status", "lga_id", "status"),
        Index("ix_complaints_category_created", "category", "created_at"),
    )


class ComplaintAttachment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "complaint_attachments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    file_url: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(Integer)
    # Stored in the database so uploads survive redeploys on hosts with ephemeral disks.
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)


class ComplaintAssignment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "complaint_assignments"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), index=True)
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extension_officers.id"), index=True)
    assigned_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(30), default="active")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ComplaintUpdate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "complaint_updates"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[ComplaintStatus | None] = mapped_column(
        SqlEnum(ComplaintStatus, name="complaint_status"),
        nullable=True,
    )
    note: Mapped[str] = mapped_column(Text)
    is_visible_to_farmer: Mapped[bool] = mapped_column(Boolean, default=True)


class FieldInspectionReport(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "field_inspection_reports"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), index=True)
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extension_officers.id"), index=True)
    findings: Mapped[str] = mapped_column(Text)
    recommendations: Mapped[str] = mapped_column(Text)
    inspection_date: Mapped[date] = mapped_column(Date)
    photographs: Mapped[str | None] = mapped_column(Text)
    resolution_summary: Mapped[str | None] = mapped_column(Text)


class AgriculturalProgramme(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "agricultural_programmes"

    title: Mapped[str] = mapped_column(String(200), index=True)
    description: Mapped[str] = mapped_column(Text)
    eligibility: Mapped[str | None] = mapped_column(Text)
    application_instructions: Mapped[str | None] = mapped_column(Text)
    opening_date: Mapped[date | None] = mapped_column(Date)
    closing_date: Mapped[date | None] = mapped_column(Date)
    responsible_department: Mapped[str] = mapped_column(String(200))
    official_contact: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ProgrammeStatus] = mapped_column(
        SqlEnum(ProgrammeStatus, name="programme_status"),
        default=ProgrammeStatus.DRAFT,
        index=True,
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProgrammeApplication(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "programme_applications"

    programme_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agricultural_programmes.id"), index=True)
    farmer_profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farmer_profiles.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="submitted", index=True)
    application_data: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index(
            "ix_programme_applications_unique",
            "programme_id",
            "farmer_profile_id",
            unique=True,
        ),
    )


class Notification(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(50), index=True)
    related_entity_type: Mapped[str | None] = mapped_column(String(50))
    related_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at"),)


class ChatbotConversation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chatbot_conversations"

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    language: Mapped[str] = mapped_column(String(10), default="en")
    title: Mapped[str | None] = mapped_column(String(200))


class ChatbotMessage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chatbot_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chatbot_conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(50))


class AuditLog(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "audit_logs"

    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    details: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_audit_logs_created_at", "created_at"),)


class StorageUnit(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A farmer's store (silo, room, cooler...) whose conditions are tracked against the crop's safe range."""

    __tablename__ = "storage_units"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    crop_key: Mapped[str] = mapped_column(String(40))
    quantity_kg: Mapped[int] = mapped_column(Integer)
    storage_type: Mapped[str | None] = mapped_column(String(60))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Only a hash of the sensor key is stored; the key itself is shown once when created.
    device_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    last_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    last_reading_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StorageReading(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "storage_readings"

    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("storage_units.id"), index=True)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    humidity_pct: Mapped[float | None] = mapped_column(Float)
    grain_moisture_pct: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="ok")

    __table_args__ = (Index("ix_storage_readings_unit_created", "unit_id", "created_at"),)


class FarmField(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A farmer's field or plot for one crop and season, used for records, costs and profit."""

    __tablename__ = "farm_fields"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    crop_key: Mapped[str] = mapped_column(String(40))
    area_ha: Mapped[float] = mapped_column(Float)
    season: Mapped[str] = mapped_column(String(40))
    planted_on: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class FarmEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One money or harvest record: kind is expense, harvest (kg harvested) or sale (kg sold and money received)."""

    __tablename__ = "farm_entries"

    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farm_fields.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    category: Mapped[str | None] = mapped_column(String(40))
    amount_naira: Mapped[int | None] = mapped_column(Integer)
    quantity_kg: Mapped[int | None] = mapped_column(Integer)
    entry_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))


class MarketPrice(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A price someone saw at a local market. Always stored per kg; the reporter is never shown to others."""

    __tablename__ = "market_prices"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    market_name: Mapped[str] = mapped_column(String(100))
    crop_key: Mapped[str] = mapped_column(String(40), index=True)
    price_per_kg: Mapped[float] = mapped_column(Float)
    reported_on: Mapped[date] = mapped_column(Date)

    __table_args__ = (Index("ix_market_prices_crop_date", "crop_key", "reported_on"),)


class CropCase(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A suspected crop problem, kept minimal (no description or photo) so clusters can be spotted early."""

    __tablename__ = "crop_cases"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    crop_text: Mapped[str] = mapped_column(String(100))
    cause_key: Mapped[str] = mapped_column(String(120), index=True)
    cause_name: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(30))
    # The reporting farmer's position when they reported, rounded to about 1 km so a field map cannot point at one farm.
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (Index("ix_crop_cases_lga_cause_created", "lga_id", "cause_key", "created_at"),)


class OutbreakAlert(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "outbreak_alerts"

    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    cause_key: Mapped[str] = mapped_column(String(120))
    cause_name: Mapped[str] = mapped_column(String(200))
    crop_text: Mapped[str | None] = mapped_column(String(100))
    farmers: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="open")
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_outbreak_alerts_lga_cause", "lga_id", "cause_key"),)


class FieldVisit(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "field_visits"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), index=True)
    farmer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extension_officers.id"), index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purpose: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="scheduled", index=True)
    outcome: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class ServiceFeedback(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "service_feedback"

    complaint_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("complaints.id"), unique=True, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    officer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("extension_officers.id"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)


class InputRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "input_requests"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    lga_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("local_government_areas.id"), index=True)
    input_type: Mapped[str] = mapped_column(String(20))
    item: Mapped[str] = mapped_column(String(120))
    quantity_kg: Mapped[int] = mapped_column(Integer)
    season: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FarmerIdentity(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A farmer's NIN (encrypted) and face-checked photo, kept apart from the ordinary profile.

    status: "pending" (waiting for staff or a verification provider), "verified" or "rejected".
    """

    __tablename__ = "farmer_identities"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    nin_encrypted: Mapped[str] = mapped_column(Text)
    nin_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # one NIN, one account
    nin_last4: Mapped[str] = mapped_column(String(4))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    photo_content_type: Mapped[str] = mapped_column(String(40), default="image/jpeg")
    face_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    verification_method: Mapped[str | None] = mapped_column(String(40))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)


class GeneratedImage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An AI-generated picture, stored in the database so it survives redeploys and is not paid for twice."""

    __tablename__ = "generated_images"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    prompt_hash: Mapped[str] = mapped_column(String(64))
    prompt: Mapped[str] = mapped_column(Text)
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    content_type: Mapped[str] = mapped_column(String(40), default="image/png")
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))

    __table_args__ = (Index("ix_generated_images_user_prompt", "user_id", "prompt_hash", unique=True),)


class ChatMessage(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One message in a community room. A room is "general" (everyone) or one LGA's group."""

    __tablename__ = "chat_messages"

    room_key: Mapped[str] = mapped_column(String(50), index=True)  # "general" or "lga:<uuid>"
    sender_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # text | voice | photo | video
    body: Mapped[str | None] = mapped_column(Text)  # the text, or a caption for a picture or video
    media_type: Mapped[str | None] = mapped_column(String(60))
    media_size: Mapped[int | None] = mapped_column(Integer)
    duration_s: Mapped[int | None] = mapped_column(Integer)  # voice notes, as reported by the phone
    media_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_announcement: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    __table_args__ = (Index("ix_chat_messages_room_created", "room_key", "created_at"),)


class ChatMedia(Base):
    """The file of a voice note, picture or video. Kept apart so message lists never load the files."""

    __tablename__ = "chat_media"

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class ChatRead(Base):
    """When someone last opened a room, to count what is new for them."""

    __tablename__ = "chat_reads"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    room_key: Mapped[str] = mapped_column(String(50), primary_key=True)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ChatReport(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chat_reports"

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (Index("ix_chat_reports_message_reporter", "message_id", "reporter_id", unique=True),)


class EmailOutbox(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Emails waiting to go out. A background worker sends them a few at a time, within the daily limit."""

    __tablename__ = "email_outbox"

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    to_email: Mapped[str] = mapped_column(String(320))
    kind: Mapped[str] = mapped_column(String(20))  # verify | notice | test
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)  # plain text; the HTML version is made from it when sending
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | sent | failed | expired
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(400))


class TranslationOverride(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A Hausa wording chosen by a reviewer. It wins over the text built into the app.

    `reviewed` means a Hausa speaker has read this line and agreed it is right. A row can have the same wording as the
    built-in text: that is how a reviewer approves a line without changing it.
    """

    __tablename__ = "translation_overrides"

    english: Mapped[str] = mapped_column(String(800), unique=True, index=True)
    hausa: Mapped[str] = mapped_column(String(1200))
    reviewed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
