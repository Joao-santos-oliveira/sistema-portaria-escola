export type AccessEventType =
  | 'ENTRY'
  | 'EXIT'
  | 'DUPLICATE'
  | 'BLOCKED_EARLY_EXIT'
  | 'IGNORED_BY_OPERATOR'
  | 'UNKNOWN_CARD'
  | 'IGNORED_INACTIVE';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  user: User;
}

export interface Guardian {
  id: number;
  student_id: number;
  full_name: string;
  relationship_type: string;
  phone: string;
  email: string | null;
  receive_notifications: boolean;
  created_at: string;
}

export interface Student {
  id: number;
  full_name: string;
  enrollment_code: string;
  grade_class: string;
  card_uid: string | null;
  is_active: boolean;
  notify_guardians: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
  guardians: Guardian[];
}

export interface UnknownCardRead {
  id: number;
  card_uid: string;
  raw_card_uid: string;
  device_code: string;
  read_count: number;
  first_seen_at: string;
  last_seen_at: string;
  resolved_student_id: number | null;
}

export interface Device {
  id: number;
  device_code: string;
  name: string;
  location: string;
  adapter_type: string;
  endpoint_url: string | null;
  is_active: boolean;
  last_seen_at: string | null;
  last_synced_at: string | null;
  created_at: string;
  is_online: boolean;
  plain_api_token?: string;
}

export interface AccessEventItem {
  id: number;
  device_id: number;
  device_code: string;
  device_name: string;
  external_event_id: string;
  student_id: number | null;
  student_name: string | null;
  enrollment_code: string | null;
  grade_class: string | null;
  card_uid: string;
  raw_card_uid: string;
  occurred_at: string;
  ingested_at: string;
  school_date: string;
  event_type: AccessEventType;
  forced_direction?: string | null;
  is_manual_entry: boolean;
  is_ignored: boolean;
  observation: string | null;
  operator_name: string | null;
  is_offline_sync: boolean;
  recalculated: boolean;
  rapid_turnaround: boolean;
  auto_closed?: boolean;
  authorized_by?: string | null;
}

export interface PresentStudentItem {
  student_id: number;
  full_name: string;
  enrollment_code: string;
  grade_class: string;
  card_uid: string | null;
  entered_at: string;
  dwell_minutes: number;
}

export interface HourlyFlowPoint {
  hour_label: string;
  entries: number;
  exits: number;
}

export interface ClassAttendanceItem {
  grade_class: string;
  total_students: number;
  attended_today: number;
  currently_inside: number;
  attendance_rate: number;
}

export interface DailyAttendancePoint {
  school_date: string;
  label: string;
  present_count: number;
  attendance_rate: number;
  forgot_card_count: number;
}

export interface OperationalObservationItem {
  severity: 'info' | 'warning' | 'highlight';
  category: string;
  title: string;
  detail: string;
  occurred_at: string | null;
}

export interface ForgotCardStudentLookup {
  student_id: number;
  full_name: string;
  enrollment_code: string;
  grade_class: string;
  has_card: boolean;
  currently_inside: boolean;
  suggested_action: 'ENTRY' | 'EXIT';
  last_event_at: string | null;
  forgot_card_count_30d: number;
}

export interface DashboardSummary {
  school_date: string;
  school_timezone: string;
  total_active_students: number;
  currently_inside_count: number;
  unique_students_attended_today: number;
  attendance_rate_today: number;
  avg_attendance_rate_7d: number;
  avg_dwell_minutes_today: number;
  peak_entry_hour: string | null;
  entries_today: number;
  exits_today: number;
  duplicates_today: number;
  blocked_early_exits_today: number;
  ignored_by_operator_today: number;
  manual_forgot_card_today: number;
  unknown_cards_today: number;
  offline_synced_today: number;
  entry_exit_lock_minutes: number;
  hourly_flow: HourlyFlowPoint[];
  class_attendance: ClassAttendanceItem[];
  daily_trend: DailyAttendancePoint[];
  observations: OperationalObservationItem[];
  present_students: PresentStudentItem[];
  recent_events: AccessEventItem[];
  devices: Device[];
  unresolved_unknown_cards: UnknownCardRead[];
}

export interface PaginatedEventsResponse {
  total: number;
  page: number;
  page_size: number;
  items: AccessEventItem[];
}

export type PeriodGranularity = 'daily' | 'weekly' | 'monthly' | 'annual';

export interface PeriodSeriesPoint {
  label: string;
  entries: number;
  exits: number;
  unique_students: number;
  attendance_rate: number;
}

export interface PeriodClassSummaryItem {
  grade_class: string;
  total_students: number;
  school_days_count: number;
  total_attendances: number;
  avg_attendance_rate: number;
  manual_forgot_card_count: number;
}

export interface PeriodStudentHighlightItem {
  student_id: number;
  full_name: string;
  grade_class: string;
  days_present: number;
  attendance_rate: number;
  forgot_card_count: number;
}

export interface PeriodAnalyticsResponse {
  granularity: PeriodGranularity;
  period_label: string;
  start_date: string;
  end_date: string;
  school_days_in_period: number;
  total_active_students: number;
  avg_attendance_rate: number;
  total_entries: number;
  total_exits: number;
  total_manual_forgot_card: number;
  total_blocked_early_exits: number;
  total_offline_synced: number;
  series: PeriodSeriesPoint[];
  class_breakdown: PeriodClassSummaryItem[];
  top_forgot_card_students: PeriodStudentHighlightItem[];
  observations: OperationalObservationItem[];
}

export interface SystemSettings {
  notifications_enabled: boolean;
  webhook_url: string;
  webhook_secret: string;
  debounce_seconds: number;
  entry_exit_lock_minutes: number;
  min_dwell_warning_minutes: number;
  notify_on_entry: boolean;
  notify_on_exit: boolean;
  updated_at: string;
}

export interface NotificationLogItem {
  id: number;
  access_event_id: number;
  guardian_id: number;
  guardian_name: string;
  guardian_phone: string;
  student_name: string;
  event_type: AccessEventType;
  status: 'PENDING' | 'SENT' | 'FAILED' | 'SKIPPED';
  attempts: number;
  response_code: number | null;
  error_message: string | null;
  sent_at: string | null;
  created_at: string;
}

export type PresencaAulaStatus =
  | 'PRESENT'
  | 'LATE'
  | 'UNSCHEDULED_SLOT'
  | 'CLASS_MISMATCH'
  | 'UNKNOWN_CARD'
  | 'IGNORED_INACTIVE';

export type SigaSyncStatus =
  | 'PENDING'
  | 'RETRYING'
  | 'SUCCESS'
  | 'FAILED'
  | 'FAILED_REVIEW'
  | 'DRY_RUN'
  | 'SKIPPED';

export interface SalaItem {
  id: number;
  codigo: string;
  nome: string;
  turma_padrao: string | null;
  capacidade: number | null;
  leitor_usb_label: string | null;
  device_id: number | null;
  is_active: boolean;
  last_read_at: string | null;
  created_at: string;
  grades_count: number;
  presencas_hoje: number;
}

export interface GradeHorariaItem {
  id: number;
  sala_id: number;
  sala_codigo: string | null;
  sala_nome: string | null;
  turma: string;
  disciplina: string;
  professor_nome: string | null;
  dia_semana: number;
  hora_inicio: string;
  hora_fim: string;
  tolerancia_antes_min: number;
  tolerancia_atraso_min: number;
  siga_diario_id: string | null;
  siga_turma_id: string | null;
  is_active: boolean;
  created_at: string;
}

export interface PresencaAulaItem {
  id: number;
  sala_id: number;
  sala_codigo: string;
  sala_nome: string;
  grade_horaria_id: number | null;
  disciplina: string | null;
  turma_aula: string | null;
  horario_aula: string | null;
  student_id: number | null;
  student_name: string | null;
  enrollment_code: string | null;
  student_grade_class: string | null;
  card_uid: string;
  school_date: string;
  occurred_at: string;
  ingested_at: string;
  status: PresencaAulaStatus;
  origem: 'USB_HID_SALA' | 'OFFLINE_SYNC' | 'MANUAL_COORDENACAO';
  siga_sync_status: SigaSyncStatus;
  observacao: string | null;
  local_aula?: string | null;
  professor_substituto?: string | null;
  professor_titular?: string | null;
}

export interface ClassroomLiveAlertStudent {
  student_id: number;
  full_name: string;
  enrollment_code: string;
  grade_class: string;
  gate_entered_at: string;
}

export interface ClassWithoutAttendanceAlert {
  grade_horaria_id: number;
  turma: string;
  disciplina: string;
  professor_nome: string | null;
  sala_nome: string | null;
  hora_inicio: string;
  hora_fim: string;
  minutes_overdue: number;
  students_at_gate: number;
}

export interface ProfessorDisciplinaItem {
  turma: string;
  disciplina: string;
  professor_nome: string | null;
  aulas_semana: number;
}

export interface FrequentForgotCardItem {
  student_id: number;
  full_name: string;
  enrollment_code: string;
  grade_class: string;
  days_count: number;
  dates: string[];
  guardians: { name: string; relationship: string; phone: string }[];
}

export interface ClassroomSummary {
  school_date: string;
  total_salas_ativas: number;
  total_grades_hoje: number;
  presencas_validas_hoje: number;
  atrasos_hoje: number;
  sem_grade_hoje: number;
  siga_pendentes: number;
  siga_sincronizados: number;
  siga_falhas: number;
  missing_in_classroom_alerts: ClassroomLiveAlertStudent[];
  classes_without_attendance?: ClassWithoutAttendanceAlert[];
}

export interface SyncSigaLogItem {
  id: number;
  idempotency_key: string;
  presenca_aula_id: number;
  student_id: number;
  student_name: string;
  enrollment_code: string;
  grade_horaria_id: number;
  turma: string;
  disciplina: string;
  school_date: string;
  status: SigaSyncStatus;
  attempts: number;
  http_status: number | null;
  siga_endpoint: string | null;
  response_summary: string | null;
  error_message: string | null;
  last_attempt_at: string | null;
  synced_at: string | null;
  created_at: string;
}
