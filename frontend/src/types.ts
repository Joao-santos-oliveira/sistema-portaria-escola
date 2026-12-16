export type AccessEventType =
  | 'ENTRY'
  | 'EXIT'
  | 'DUPLICATE'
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
  is_offline_sync: boolean;
  recalculated: boolean;
  rapid_turnaround: boolean;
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

export interface DashboardSummary {
  school_date: string;
  school_timezone: string;
  total_active_students: number;
  currently_inside_count: number;
  unique_students_attended_today: number;
  entries_today: number;
  exits_today: number;
  duplicates_today: number;
  unknown_cards_today: number;
  offline_synced_today: number;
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

export interface SystemSettings {
  notifications_enabled: boolean;
  webhook_url: string;
  webhook_secret: string;
  debounce_seconds: number;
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
