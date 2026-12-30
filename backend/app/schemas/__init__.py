from datetime import date, datetime, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import (
    AccessEventType,
    NotificationStatus,
    PresencaAulaOrigem,
    PresencaAulaStatus,
    SigaSyncStatus,
)


# ==============================================================================
# Auth & Users
# ==============================================================================
class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: "UserRead"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=4)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    role: Literal["admin", "sala"] = "sala"
    is_active: bool = True


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    role: Literal["admin", "sala"] | None = None
    is_active: bool | None = None


# ==============================================================================
# Guardians
# ==============================================================================
class GuardianBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    relationship_type: str = Field(default="Responsável", max_length=80)
    phone: str = Field(min_length=8, max_length=40)
    email: str | None = None
    receive_notifications: bool = True


class GuardianCreate(GuardianBase):
    student_id: int


class GuardianUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    relationship_type: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, min_length=8, max_length=40)
    email: str | None = None
    receive_notifications: bool | None = None


class GuardianRead(GuardianBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    created_at: datetime


# ==============================================================================
# Students & Cards
# ==============================================================================
class StudentBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    enrollment_code: str = Field(min_length=1, max_length=80)
    grade_class: str = Field(min_length=1, max_length=100)
    card_uid: str | None = None
    is_active: bool = True
    notify_guardians: bool = False
    notes: str | None = None


class StudentCreate(StudentBase):
    pass


class StudentUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    enrollment_code: str | None = Field(default=None, min_length=1, max_length=80)
    grade_class: str | None = Field(default=None, min_length=1, max_length=100)
    card_uid: str | None = None
    clear_card: bool = False
    is_active: bool | None = None
    notify_guardians: bool | None = None
    notes: str | None = None


class BindCardRequest(BaseModel):
    card_uid: str = Field(min_length=1, max_length=128)


class StudentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    enrollment_code: str
    grade_class: str
    card_uid: str | None
    is_active: bool
    notify_guardians: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime
    guardians: list[GuardianRead] = Field(default_factory=list)


class CsvImportSummary(BaseModel):
    created: int
    updated: int
    errors: list[str]


class UnknownCardReadSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    card_uid: str
    raw_card_uid: str
    device_code: str
    read_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_student_id: int | None


# ==============================================================================
# Devices & Ingestion
# ==============================================================================
class DeviceCreate(BaseModel):
    device_code: str = Field(min_length=2, max_length=100)
    name: str = Field(min_length=2, max_length=200)
    location: str = Field(default="Portaria Principal", max_length=200)
    adapter_type: str = Field(default="generic_webhook", max_length=80)
    api_token: str | None = None
    endpoint_url: str | None = None
    pull_auth_token: str | None = None
    is_active: bool = True


class DeviceUpdate(BaseModel):
    name: str | None = None
    location: str | None = None
    adapter_type: str | None = None
    endpoint_url: str | None = None
    pull_auth_token: str | None = None
    is_active: bool | None = None


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_code: str
    name: str
    location: str
    adapter_type: str
    endpoint_url: str | None
    is_active: bool
    last_seen_at: datetime | None
    last_synced_at: datetime | None
    created_at: datetime
    is_online: bool = False


class DeviceCreatedWithToken(DeviceRead):
    plain_api_token: str


class GenericEventInput(BaseModel):
    event_id: str | None = None
    card_uid: str = Field(min_length=1, max_length=128)
    occurred_at: datetime | None = None
    is_offline_sync: bool = False
    forced_direction: str | None = None
    metadata: dict[str, Any] | None = None


class GenericBatchIngestRequest(BaseModel):
    device_code: str | None = None
    events: list[GenericEventInput] = Field(min_length=1, max_length=2000)


class IngestedEventResult(BaseModel):
    external_event_id: str
    card_uid: str
    status: str  # "processed" | "already_processed" | "invalid"
    event_type: AccessEventType | None = None
    student_id: int | None = None
    student_name: str | None = None
    grade_class: str | None = None
    occurred_at: datetime | None = None
    recalculated_day: bool = False
    detail: str | None = None


class BatchIngestResponse(BaseModel):
    device_code: str
    total_received: int
    processed: int
    duplicates_idempotent: int
    recalculated_days: int
    results: list[IngestedEventResult]


# ==============================================================================
# Access Events, Dashboard & Reports
# ==============================================================================
class AccessEventRead(BaseModel):
    id: int
    device_id: int
    device_code: str
    device_name: str
    external_event_id: str
    student_id: int | None
    student_name: str | None
    enrollment_code: str | None
    grade_class: str | None
    card_uid: str
    raw_card_uid: str
    occurred_at: datetime
    ingested_at: datetime
    school_date: date
    event_type: AccessEventType
    forced_direction: str | None = None
    is_manual_entry: bool = False
    is_ignored: bool = False
    observation: str | None = None
    operator_name: str | None = None
    is_offline_sync: bool
    recalculated: bool
    rapid_turnaround: bool
    auto_closed: bool = False
    authorized_by: str | None = None


class PresentStudentItem(BaseModel):
    student_id: int
    full_name: str
    enrollment_code: str
    grade_class: str
    card_uid: str | None
    entered_at: datetime
    dwell_minutes: int


class HourlyFlowPoint(BaseModel):
    hour_label: str
    entries: int
    exits: int


class ClassAttendanceItem(BaseModel):
    grade_class: str
    total_students: int
    attended_today: int
    currently_inside: int
    attendance_rate: float


class DailyAttendancePoint(BaseModel):
    school_date: date
    label: str
    present_count: int
    attendance_rate: float
    forgot_card_count: int


class OperationalObservationItem(BaseModel):
    severity: str  # "info" | "warning" | "highlight"
    category: str
    title: str
    detail: str
    occurred_at: datetime | None = None


class ForgotCardStudentLookup(BaseModel):
    student_id: int
    full_name: str
    enrollment_code: str
    grade_class: str
    has_card: bool
    currently_inside: bool
    suggested_action: str  # "ENTRY" | "EXIT"
    last_event_at: datetime | None = None
    forgot_card_count_30d: int = 0


class DashboardSummary(BaseModel):
    school_date: date
    school_timezone: str
    total_active_students: int
    currently_inside_count: int
    unique_students_attended_today: int
    attendance_rate_today: float
    avg_attendance_rate_7d: float
    avg_dwell_minutes_today: int
    peak_entry_hour: str | None
    entries_today: int
    exits_today: int
    duplicates_today: int
    blocked_early_exits_today: int
    ignored_by_operator_today: int
    manual_forgot_card_today: int
    unknown_cards_today: int
    offline_synced_today: int
    entry_exit_lock_minutes: int
    hourly_flow: list[HourlyFlowPoint]
    class_attendance: list[ClassAttendanceItem]
    daily_trend: list[DailyAttendancePoint]
    observations: list[OperationalObservationItem]
    present_students: list[PresentStudentItem]
    recent_events: list[AccessEventRead]
    devices: list[DeviceRead]
    unresolved_unknown_cards: list[UnknownCardReadSchema]


class PaginatedEventsResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AccessEventRead]


class PeriodSeriesPoint(BaseModel):
    label: str
    entries: int
    exits: int
    unique_students: int
    attendance_rate: float


class PeriodClassSummaryItem(BaseModel):
    grade_class: str
    total_students: int
    school_days_count: int
    total_attendances: int
    avg_attendance_rate: float
    manual_forgot_card_count: int


class PeriodStudentHighlightItem(BaseModel):
    student_id: int
    full_name: str
    grade_class: str
    days_present: int
    attendance_rate: float
    forgot_card_count: int


class PeriodAnalyticsResponse(BaseModel):
    granularity: str  # "daily" | "weekly" | "monthly" | "annual"
    period_label: str
    start_date: date
    end_date: date
    school_days_in_period: int
    total_active_students: int
    avg_attendance_rate: float
    total_entries: int
    total_exits: int
    total_manual_forgot_card: int
    total_blocked_early_exits: int
    total_offline_synced: int
    series: list[PeriodSeriesPoint]
    class_breakdown: list[PeriodClassSummaryItem]
    top_forgot_card_students: list[PeriodStudentHighlightItem]
    observations: list[OperationalObservationItem]


class ManualAccessRecordRequest(BaseModel):
    student_id: int
    occurred_at: datetime | None = None
    forced_direction: str | None = Field(
        default=None, description="Optional override: ENTRY or EXIT"
    )
    reason: str | None = Field(
        default="Esqueceu o cartão RFID em casa", max_length=500
    )
    authorized_by: str | None = Field(
        default=None,
        max_length=160,
        description="Quem autorizou a saída antecipada (libera o bloqueio anti-engano)",
    )


class EventOperatorActionRequest(BaseModel):
    is_ignored: bool | None = None
    forced_direction: str | None = Field(
        default=None, description="AUTO, ENTRY, or EXIT"
    )
    observation: str | None = Field(default=None, max_length=500)
    authorized_by: str | None = Field(default=None, max_length=160)


# ==============================================================================
# Settings & Notifications
# ==============================================================================
class SystemSettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notifications_enabled: bool
    webhook_url: str
    webhook_secret: str
    debounce_seconds: int
    entry_exit_lock_minutes: int
    min_dwell_warning_minutes: int
    notify_on_entry: bool
    notify_on_exit: bool
    updated_at: datetime


class SystemSettingUpdate(BaseModel):
    notifications_enabled: bool | None = None
    webhook_url: str | None = None
    webhook_secret: str | None = None
    debounce_seconds: int | None = Field(default=None, ge=5, le=600)
    entry_exit_lock_minutes: int | None = Field(default=None, ge=0, le=240)
    min_dwell_warning_minutes: int | None = Field(default=None, ge=1, le=240)
    notify_on_entry: bool | None = None
    notify_on_exit: bool | None = None


class NotificationLogRead(BaseModel):
    id: int
    access_event_id: int
    guardian_id: int
    guardian_name: str
    guardian_phone: str
    student_name: str
    event_type: AccessEventType
    status: NotificationStatus
    attempts: int
    response_code: int | None
    error_message: str | None
    sent_at: datetime | None
    created_at: datetime


# ==============================================================================
# 14 Salas de Aula, Grade Horária, Presença Passiva & SIGA Activesoft
# ==============================================================================
class SalaCreate(BaseModel):
    codigo: str = Field(min_length=2, max_length=80, description="Ex: sala-01")
    nome: str = Field(min_length=2, max_length=200, description="Ex: Sala 01 - 6º Ano EF")
    turma_padrao: str | None = Field(default=None, max_length=100)
    capacidade: int | None = Field(default=35, ge=1, le=200)
    leitor_usb_label: str | None = Field(default=None, max_length=160)
    device_id: int | None = None
    is_active: bool = True


class SalaUpdate(BaseModel):
    nome: str | None = Field(default=None, min_length=2, max_length=200)
    turma_padrao: str | None = None
    capacidade: int | None = Field(default=None, ge=1, le=200)
    leitor_usb_label: str | None = None
    device_id: int | None = None
    is_active: bool | None = None


class SalaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nome: str
    turma_padrao: str | None
    capacidade: int | None
    leitor_usb_label: str | None
    device_id: int | None
    is_active: bool
    last_read_at: datetime | None
    created_at: datetime
    grades_count: int = 0
    presencas_hoje: int = 0


class GradeHorariaCreate(BaseModel):
    sala_id: int
    turma: str = Field(min_length=1, max_length=100)
    disciplina: str = Field(min_length=1, max_length=160)
    professor_nome: str | None = Field(default=None, max_length=200)
    dia_semana: int = Field(ge=0, le=6, description="0=Segunda .. 6=Domingo")
    hora_inicio: time
    hora_fim: time
    tolerancia_antes_min: int = Field(default=10, ge=0, le=60)
    tolerancia_atraso_min: int = Field(default=15, ge=0, le=120)
    siga_diario_id: str | None = Field(default=None, max_length=100)
    siga_turma_id: str | None = Field(default=None, max_length=100)
    is_active: bool = True


class GradeHorariaUpdate(BaseModel):
    sala_id: int | None = None
    turma: str | None = Field(default=None, min_length=1, max_length=100)
    disciplina: str | None = Field(default=None, min_length=1, max_length=160)
    professor_nome: str | None = None
    dia_semana: int | None = Field(default=None, ge=0, le=6)
    hora_inicio: time | None = None
    hora_fim: time | None = None
    tolerancia_antes_min: int | None = Field(default=None, ge=0, le=60)
    tolerancia_atraso_min: int | None = Field(default=None, ge=0, le=120)
    siga_diario_id: str | None = None
    siga_turma_id: str | None = None
    is_active: bool | None = None


class GradeHorariaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sala_id: int
    sala_codigo: str | None = None
    sala_nome: str | None = None
    turma: str
    disciplina: str
    professor_nome: str | None
    dia_semana: int
    hora_inicio: time
    hora_fim: time
    tolerancia_antes_min: int
    tolerancia_atraso_min: int
    siga_diario_id: str | None
    siga_turma_id: str | None
    is_active: bool
    created_at: datetime


class SalaReadingInput(BaseModel):
    sala_id: str | int = Field(description="Código (ex: 'sala-01') ou ID numérico da sala")
    card_uid: str = Field(min_length=1, max_length=128)
    timestamp: datetime | str | None = None
    event_id: str | None = None
    is_offline_sync: bool = False
    active_turma: str | None = Field(default=None, max_length=100)
    override_disciplina: str | None = Field(default=None, max_length=160)
    override_id: str | None = Field(default=None, max_length=80)
    allow_other_classes: bool = False
    repeat_slots: int = Field(
        default=0,
        ge=-1,
        le=12,
        description="0=só esta aula; N=replica nas próximas N aulas da turma; -1=todas as restantes do dia",
    )
    local_aula: str | None = Field(default=None, max_length=80)
    substitute_teacher: str | None = Field(default=None, max_length=200)


class SalaBatchEventItem(BaseModel):
    sala_id: str | int | None = None
    card_uid: str = Field(min_length=1, max_length=128)
    timestamp: datetime | str | None = None
    event_id: str | None = None
    is_offline_sync: bool = False
    active_turma: str | None = Field(default=None, max_length=100)
    override_disciplina: str | None = Field(default=None, max_length=160)
    override_id: str | None = Field(default=None, max_length=80)
    allow_other_classes: bool = False
    repeat_slots: int = Field(default=0, ge=-1, le=12)
    local_aula: str | None = Field(default=None, max_length=80)
    substitute_teacher: str | None = Field(default=None, max_length=200)


class SalaBatchReadingInput(BaseModel):
    sala_id: str | int | None = None
    events: list[SalaBatchEventItem] = Field(min_length=1, max_length=2000)


class SalaReadingResultItem(BaseModel):
    external_event_id: str
    sala_codigo: str
    card_uid: str
    result_status: str  # "registered" | "already_registered" | "already_processed_event"
    attendance_status: PresencaAulaStatus
    presenca_id: int | None = None
    student_id: int | None = None
    student_name: str | None = None
    student_grade_class: str | None = None
    grade_horaria_id: int | None = None
    disciplina: str | None = None
    occurred_at: datetime
    siga_queued: bool = False
    replicated_slots: int = 0
    detail: str | None = None


class SalaReadingResponse(BaseModel):
    total_received: int
    registered: int
    duplicates_skipped: int
    siga_queued_count: int
    results: list[SalaReadingResultItem]


class PresencaAulaRead(BaseModel):
    id: int
    sala_id: int
    sala_codigo: str
    sala_nome: str
    grade_horaria_id: int | None
    disciplina: str | None
    turma_aula: str | None
    horario_aula: str | None
    student_id: int | None
    student_name: str | None
    enrollment_code: str | None
    student_grade_class: str | None
    card_uid: str
    school_date: date
    occurred_at: datetime
    ingested_at: datetime
    status: PresencaAulaStatus
    origem: PresencaAulaOrigem
    siga_sync_status: SigaSyncStatus
    observacao: str | None
    local_aula: str | None = None
    professor_substituto: str | None = None
    professor_titular: str | None = None


class ManualClassroomAttendanceRequest(BaseModel):
    sala_id: int
    grade_horaria_id: int | None = None
    student_id: int
    active_turma: str | None = Field(default=None, max_length=100)
    override_disciplina: str | None = Field(default=None, max_length=160)
    occurred_at: datetime | None = None
    observacao: str | None = Field(
        default="Presença lançada manualmente pela coordenação", max_length=500
    )
    repeat_slots: int = Field(default=0, ge=-1, le=12)
    local_aula: str | None = Field(default=None, max_length=80)
    substitute_teacher: str | None = Field(default=None, max_length=200)


class ClassroomLiveAlertStudent(BaseModel):
    student_id: int
    full_name: str
    enrollment_code: str
    grade_class: str
    gate_entered_at: datetime


class ClassWithoutAttendanceAlert(BaseModel):
    grade_horaria_id: int
    turma: str
    disciplina: str
    professor_nome: str | None = None
    sala_nome: str | None = None
    hora_inicio: str
    hora_fim: str
    minutes_overdue: int
    students_at_gate: int


class ProfessorDisciplinaItem(BaseModel):
    turma: str
    disciplina: str
    professor_nome: str | None = None
    aulas_semana: int = 0


class ProfessorDisciplinaUpsert(BaseModel):
    turma: str = Field(min_length=1, max_length=100)
    disciplina: str = Field(min_length=1, max_length=160)
    professor_nome: str | None = Field(default=None, max_length=200)
    apply_to_grades: bool = True


class FrequentForgotCardItem(BaseModel):
    student_id: int
    full_name: str
    enrollment_code: str
    grade_class: str
    days_count: int
    dates: list[date]
    guardians: list[dict[str, str]] = []


class ClassroomSummaryResponse(BaseModel):
    school_date: date
    total_salas_ativas: int
    total_grades_hoje: int
    presencas_validas_hoje: int
    atrasos_hoje: int
    sem_grade_hoje: int
    siga_pendentes: int
    siga_sincronizados: int
    siga_falhas: int
    missing_in_classroom_alerts: list[ClassroomLiveAlertStudent]
    classes_without_attendance: list["ClassWithoutAttendanceAlert"] = []


class SyncSigaLogRead(BaseModel):
    id: int
    idempotency_key: str
    presenca_aula_id: int
    student_id: int
    student_name: str
    enrollment_code: str
    grade_horaria_id: int
    turma: str
    disciplina: str
    school_date: date
    status: SigaSyncStatus
    attempts: int
    http_status: int | None
    siga_endpoint: str | None
    response_summary: str | None
    error_message: str | None
    last_attempt_at: datetime | None
    synced_at: datetime | None
    created_at: datetime
