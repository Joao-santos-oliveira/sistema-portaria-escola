from datetime import UTC, date, datetime, time
import enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    LargeBinary,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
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


class PresencaAulaStatus(str, enum.Enum):
    PRESENT = "PRESENT"
    LATE = "LATE"
    UNSCHEDULED_SLOT = "UNSCHEDULED_SLOT"
    CLASS_MISMATCH = "CLASS_MISMATCH"
    UNKNOWN_CARD = "UNKNOWN_CARD"
    IGNORED_INACTIVE = "IGNORED_INACTIVE"


class PresencaAulaOrigem(str, enum.Enum):
    USB_HID_SALA = "USB_HID_SALA"
    OFFLINE_SYNC = "OFFLINE_SYNC"
    MANUAL_COORDENACAO = "MANUAL_COORDENACAO"


class SigaSyncStatus(str, enum.Enum):
    PENDING = "PENDING"
    RETRYING = "RETRYING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    DRY_RUN = "DRY_RUN"
    FAILED_REVIEW = "FAILED_REVIEW"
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
    auto_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    authorized_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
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


class Sala(Base):
    __tablename__ = "salas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    turma_padrao: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    capacidade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    leitor_usb_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    grades: Mapped[list["GradeHoraria"]] = relationship(
        back_populates="sala", cascade="all, delete-orphan"
    )
    presencas: Mapped[list["PresencaAula"]] = relationship(back_populates="sala")


class GradeHoraria(Base):
    __tablename__ = "grades_horarias"
    __table_args__ = (
        Index("ix_grades_sala_dia_ativo", "sala_id", "dia_semana", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sala_id: Mapped[int] = mapped_column(
        ForeignKey("salas.id", ondelete="CASCADE"), index=True, nullable=False
    )
    turma: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    disciplina: Mapped[str] = mapped_column(String(160), nullable=False)
    professor_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    dia_semana: Mapped[int] = mapped_column(Integer, index=True, nullable=False)  # 0=Seg .. 6=Dom
    hora_inicio: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    hora_fim: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    tolerancia_antes_min: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    tolerancia_atraso_min: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    siga_diario_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    siga_turma_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    sala: Mapped["Sala"] = relationship(back_populates="grades")
    presencas: Mapped[list["PresencaAula"]] = relationship(back_populates="grade_horaria")


class PresencaAula(Base):
    __tablename__ = "presencas_aula"
    __table_args__ = (
        UniqueConstraint(
            "device_id", "external_event_id", name="uq_presenca_device_external_event"
        ),
        Index(
            "ix_presenca_student_grade_date",
            "student_id",
            "grade_horaria_id",
            "school_date",
        ),
        Index("ix_presenca_sala_date", "sala_id", "school_date", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sala_id: Mapped[int] = mapped_column(
        ForeignKey("salas.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    grade_horaria_id: Mapped[int | None] = mapped_column(
        ForeignKey("grades_horarias.id", ondelete="SET NULL"), index=True, nullable=True
    )
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), index=True, nullable=True
    )
    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    external_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    school_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    raw_card_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    card_uid: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    status: Mapped[PresencaAulaStatus] = mapped_column(
        Enum(PresencaAulaStatus, native_enum=False, length=32), nullable=False
    )
    origem: Mapped[PresencaAulaOrigem] = mapped_column(
        Enum(PresencaAulaOrigem, native_enum=False, length=32),
        default=PresencaAulaOrigem.USB_HID_SALA,
        nullable=False,
    )
    siga_sync_status: Mapped[SigaSyncStatus] = mapped_column(
        Enum(SigaSyncStatus, native_enum=False, length=32),
        default=SigaSyncStatus.SKIPPED,
        nullable=False,
    )
    disciplina_efetiva: Mapped[str | None] = mapped_column(String(160), nullable=True)
    turma_efetiva: Mapped[str | None] = mapped_column(String(100), nullable=True)
    local_aula: Mapped[str | None] = mapped_column(String(120), nullable=True)
    professor_substituto: Mapped[str | None] = mapped_column(String(200), nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)

    sala: Mapped["Sala"] = relationship(back_populates="presencas")
    grade_horaria: Mapped["GradeHoraria | None"] = relationship(back_populates="presencas")
    student: Mapped["Student | None"] = relationship()
    device: Mapped["Device"] = relationship()
    siga_logs: Mapped[list["SyncSigaLog"]] = relationship(
        back_populates="presenca_aula", cascade="all, delete-orphan"
    )


class SyncSigaLog(Base):
    __tablename__ = "sync_siga_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(
        String(180), unique=True, index=True, nullable=False
    )
    presenca_aula_id: Mapped[int] = mapped_column(
        ForeignKey("presencas_aula.id", ondelete="CASCADE"), index=True, nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True, nullable=False
    )
    grade_horaria_id: Mapped[int] = mapped_column(
        ForeignKey("grades_horarias.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[SigaSyncStatus] = mapped_column(
        Enum(SigaSyncStatus, native_enum=False, length=32),
        default=SigaSyncStatus.PENDING,
        index=True,
        nullable=False,
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    siga_endpoint: Mapped[str | None] = mapped_column(String(500), nullable=True)
    request_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    response_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    presenca_aula: Mapped["PresencaAula"] = relationship(back_populates="siga_logs")
    student: Mapped["Student"] = relationship()
    grade_horaria: Mapped["GradeHoraria"] = relationship()



class ProfessorDisciplina(Base):
    """Associação editável entre (turma/sala, disciplina) e o professor titular."""

    __tablename__ = "professores_disciplinas"
    __table_args__ = (
        UniqueConstraint("turma", "disciplina", name="uq_professor_turma_disciplina"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    turma: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    disciplina: Mapped[str] = mapped_column(String(160), nullable=False)
    professor_nome: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DailyClosingReport(Base):
    """PDF de fechamento diário (por turma) gerado automaticamente às 18h."""

    __tablename__ = "daily_closing_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_date: Mapped[date] = mapped_column(Date, unique=True, index=True, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    pdf_content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
