from datetime import UTC, date, datetime
import enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class AccessEventType(str, enum.Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    DUPLICATE = "DUPLICATE"
    BLOCKED_EARLY_EXIT = "BLOCKED_EARLY_EXIT"
    IGNORED_BY_OPERATOR = "IGNORED_BY_OPERATOR"
    UNKNOWN_CARD = "UNKNOWN_CARD"
    IGNORED_INACTIVE = "IGNORED_INACTIVE"


class NotificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(50), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_code: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(200), default="Portaria Principal", nullable=False)
    adapter_type: Mapped[str] = mapped_column(
        String(80), default="generic_webhook", nullable=False
    )
    api_token_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    endpoint_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pull_auth_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    events: Mapped[list["AccessEvent"]] = relationship(back_populates="device")


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    enrollment_code: Mapped[str] = mapped_column(
        String(80), unique=True, index=True, nullable=False
    )
    grade_class: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    card_uid: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    notify_guardians: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    guardians: Mapped[list["Guardian"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    access_events: Mapped[list["AccessEvent"]] = relationship(back_populates="student")


class Guardian(Base):
    __tablename__ = "guardians"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relationship_type: Mapped[str] = mapped_column(
        String(80), default="Responsável", nullable=False
    )
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    receive_notifications: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    student: Mapped["Student"] = relationship(back_populates="guardians")


class AccessEvent(Base):
    __tablename__ = "access_events"
    __table_args__ = (
        UniqueConstraint("device_id", "external_event_id", name="uq_device_external_event"),
        Index("ix_access_events_student_school_date", "student_id", "school_date", "occurred_at"),
        Index("ix_access_events_school_date_type", "school_date", "event_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    external_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), index=True, nullable=True
    )
    raw_card_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    card_uid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    school_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    event_type: Mapped[AccessEventType] = mapped_column(
        Enum(AccessEventType, native_enum=False, length=32), nullable=False
    )
    forced_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_manual_entry: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_ignored: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_offline_sync: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recalculated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rapid_turnaround: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    device: Mapped["Device"] = relationship(back_populates="events")
    student: Mapped["Student | None"] = relationship(back_populates="access_events")


class UnknownCardRead(Base):
    __tablename__ = "unknown_card_reads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    raw_card_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    device_code: Mapped[str] = mapped_column(String(100), nullable=False)
    read_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    resolved_student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True
    )


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    access_event_id: Mapped[int] = mapped_column(
        ForeignKey("access_events.id", ondelete="CASCADE"), index=True, nullable=False
    )
    guardian_id: Mapped[int] = mapped_column(
        ForeignKey("guardians.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus, native_enum=False, length=32),
        default=NotificationStatus.PENDING,
        nullable=False,
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    webhook_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    webhook_secret: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    debounce_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    entry_exit_lock_minutes: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    min_dwell_warning_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    notify_on_entry: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_on_exit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
