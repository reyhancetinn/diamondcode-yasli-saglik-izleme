// Backend ile konuşan tek yer. Diğer sayfalar isteklerini buradan yapar.
// Giriş yapılmışsa JWT token her isteğe otomatik eklenir (DC-05).

const TOKEN_KEY = 'dc_token'
const SESSION_HEADER = 'X-Session-Token'
/** Oturum süresi dolunca (FR-05) yayınlanan olay; AuthContext dinler. */
export const SESSION_EXPIRED_EVENT = 'dc-session-expired'
/** Belirteç her değiştiğinde yayınlanır; AuthContext hareketsizlik sayacını yeniler. */
export const TOKEN_CHANGED_EVENT = 'dc-token-changed'

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    // Tarayıcı depolamaya izin vermiyorsa oturum yalnızca bu sekmede kalır.
  }
  window.dispatchEvent(new Event(TOKEN_CHANGED_EVENT))
}

/** Belirtecin bitiş zamanı (ms); okunamazsa null. İmza doğrulaması backend'dedir. */
export function tokenExpiry(token: string | null): number | null {
  if (!token) return null
  try {
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const payload = JSON.parse(atob(part)) as { exp?: number }
    return typeof payload.exp === 'number' ? payload.exp * 1000 : null
  } catch {
    return null
  }
}

/** Backend'in döndürdüğü hata (status kodu + Türkçe mesaj). */
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// FastAPI hata gövdesinden okunabilir mesaj çıkarır.
function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const msg = String((detail[0] as { msg?: string }).msg ?? '')
    return msg.replace(/^Value error, /, '') || 'Girilen bilgiler geçersiz.'
  }
  if (status >= 500) return 'Sunucuda bir hata oluştu. Lütfen tekrar deneyin.'
  return `İstek başarısız (${status}).`
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, "Sunucuya ulaşılamadı. Backend çalışıyor mu?")
  }

  // FR-05 kayan oturum: başarılı her istekte backend yeni belirteç döner.
  const renewed = response.headers.get(SESSION_HEADER)
  if (renewed && response.ok && getToken()) setToken(renewed)

  const data = await response.json().catch(() => null)
  if (response.status === 401 && token) {
    // Oturum süresi dolmuş veya geçersiz: giriş sayfasına dönülür.
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
  }
  if (!response.ok) throw new ApiError(response.status, errorMessage(response.status, data))
  return data as T
}

export const apiGet = <T>(path: string) => request<T>('GET', path)
export const apiPost = <T>(path: string, body?: unknown) => request<T>('POST', path, body)
export const apiPatch = <T>(path: string, body?: unknown) => request<T>('PATCH', path, body)
export const apiPut = <T>(path: string, body?: unknown) => request<T>('PUT', path, body)

// ---------------------------------------------------------------- hasta/ölçüm tipleri (DC-09)
export type AccessiblePatient = {
  patient_id: number
  full_name: string
  birth_date: string
  // Kullanıcının bu hastadaki izinleri (FR-42: izin dışı alan arayüzde gösterilmez)
  can_view_readings: boolean
  can_enter_readings: boolean
  can_view_labs: boolean
  can_void: boolean
}

export type ReadingType = 'GLUCOSE' | 'BP' | 'HEART_RATE' | 'SPO2' | 'TEMPERATURE' | 'WEIGHT'

export type AlertBrief = {
  alert_id: number
  severity: 'INFO' | 'WARNING' | 'URGENT'
  status: string
  message: string
}

export type Reading = {
  reading_id: number
  patient_id: number
  reading_type: ReadingType
  value_primary: number
  value_secondary: number | null
  unit: string
  measured_at: string
  source: string
  context_tag: string | null
  status: 'ACTIVE' | 'VOIDED'
  void_reason: string | null
  entered_by_user_id: number
  entered_by_name: string
  // Türetilmiş değerler (FR-21/22/23); karşılaştırma yoksa null
  diff: number | null
  diff_secondary: number | null
  diff_pct: number | null
  rate_per_hour: number | null
  bmi: number | null
}

export type ReadingCreated = {
  reading_id: number
  patient_id: number
  reading_type: ReadingType
  value_primary: number
  value_secondary: number | null
  unit: string
  measured_at: string
  status: string
  bmi: number | null
  triggered_alerts: AlertBrief[]
}

// ---------------------------------------------------------------- laboratuvar (DC-10)
export type LabResult = {
  lab_id: number
  patient_id: number
  test_name: string
  result_value: number
  unit: string
  collected_at: string
  source: string
  ref_range_low: number | null
  ref_range_high: number | null
  doctor_comment: string | null
  entered_by_user_id: number
  entered_by_name: string
  created_at: string
}

// ---------------------------------------------------------------- tipler
export type HealthResponse = {
  status: string
  database: 'ok' | 'unreachable'
}

export type Role = 'HASTA' | 'DOKTOR' | 'BAKICI' | 'YONETICI'

export type UserInfo = {
  user_id: number
  email: string
  full_name: string
  role: Role
}

export type LoginResponse = {
  access_token: string
  token_type: string
  expires_in_minutes: number
  user: UserInfo
}

export type RegisterRequest = {
  full_name: string
  email: string
  password: string
  phone?: string
  role: 'HASTA' | 'DOKTOR' | 'BAKICI'
  kvkk_consent: boolean
  birth_date?: string
  height_cm?: number
  gender?: 'K' | 'E'
  license_no?: string
  specialty?: string
  institution?: string
}

export type PendingUser = {
  user_id: number
  full_name: string
  email: string
  phone: string | null
  requested_role: Role
  created_at: string
  license_no: string | null
  specialty: string | null
  institution: string | null
}

export type DecisionResult = {
  user_id: number
  is_active: boolean
  message: string
}

export type RegisterResponse = {
  user_id: number
  message: string
}
// ---------------------------------------------------------------- bakıcı izinleri (E1–E3)
export type CaregiverPermissionKey =
  | 'can_view_readings'
  | 'can_view_labs'
  | 'can_receive_alerts'
  | 'can_enter_readings'

export type CaregiverPermissions = Record<CaregiverPermissionKey, boolean>

export type CaregiverFound = {
  user_id: number
  full_name: string
  email: string
}

export type CaregiverAssignment = CaregiverPermissions & {
  assignment_id: number
  caregiver_user_id: number
  caregiver_name: string
  caregiver_email: string
  status: 'ACTIVE' | 'ENDED'
  start_date: string
  end_date: string | null
}

export type CaregiverPatient = CaregiverPermissions & {
  assignment_id: number
  patient_id: number
  patient_name: string
  start_date: string
}

// ---------------------------------------------------------------- yönetici paneli (B3)
export type FailedLogin = {
  occurred_at: string
  email: string | null
  outcome: 'FAILURE' | 'DENIED'
  reason: string | null
  ip_address: string | null
}

export type AdminDashboardData = {
  users_by_role: Record<Role, number>
  total_active_users: number
  pending_accounts: number
  failed_logins_24h: number
  recent_failed_logins: FailedLogin[]
  backup: { status: string; last_backup_at: string | null; note: string }
}

// ---------------------------------------------------------------- uyarılar (hasta paneli · G1)
// GET /api/alerts (Elif, D3). Hasta panelinin ihtiyaç duyduğu alanlar; ek alanlar yok sayılır.
export type AlertSeverity = 'INFO' | 'WARNING' | 'URGENT'
export type AlertStatus = 'NEW' | 'NOTIFIED' | 'ACKNOWLEDGED' | 'UNDER_REVIEW' | 'RESOLVED'

export type AlertItem = {
  alert_id: number
  severity: AlertSeverity
  status: AlertStatus
  message: string
  generated_at?: string
  occurrence_count?: number
}

// ---------------------------------------------------------------- kural yönetimi (D1 · DC-12)
export type RuleKind = 'THRESHOLD' | 'TREND'
export type RuleApproval = 'DRAFT' | 'CLINICALLY_VALIDATED' | 'ACTIVE' | 'RETIRED'

export type AlertRule = {
  rule_id: number
  patient_id: number | null
  name: string
  reading_type: ReadingType
  rule_kind: RuleKind
  condition_params: Record<string, unknown>
  severity: AlertSeverity
  approval_status: RuleApproval
  source_reference: string | null
  version: number
  created_by_user_id: number
  created_by_name: string
  approved_by_user_id: number | null
  approved_by_name: string | null
  created_at: string
  approved_at: string | null
  is_system: boolean // Proje 3 (CR-10): genel kural = sistem eşiği, doktor değiştiremez
  loosens_system_rule_id: number | null // Proje 3 (K5): aynı yöndeki sistem eşiğinden gevşekse o kural
}

// Proje 3 (D8): hazır kural şablonu; eşik değeri ve kaynak doktordan gelir
export type RuleTemplate = {
  key: string
  title: string
  reading_type: ReadingType
  rule_kind: RuleKind
  operator: string | null
  field: string | null
  n: number | null
  direction: string | null
  severity: AlertSeverity
  hint: string
}

export type RuleCreate = {
  name: string
  reading_type: ReadingType
  rule_kind: RuleKind
  condition_params: Record<string, unknown>
  severity: AlertSeverity
  patient_id?: number | null
}

// ---------------------------------------------------------------- Uyarı Merkezi (D3/D4 · DC-13; Proje 3)
export type ResolutionAction =
  | 'PATIENT_CALLED'
  | 'MEDICATION_ADJUSTED'
  | 'APPOINTMENT_GIVEN'
  | 'REFERRED_EMERGENCY'
  | 'FALSE_ALARM'
  | 'OTHER'
  | 'READING_VOIDED' // sistem kapatır: tetikleyen ölçüm iptal edildi (CR-12); doktor seçemez

export type AlertSeenBy = { user_id: number; full_name: string; role: Role; seen_at: string }

export type AlertDetail = AlertItem & {
  patient_id: number
  patient_name: string
  rule_id: number
  /** Yalnızca doktora dolu gelir; hasta ve bakıcıya teknik kural adı gösterilmez. */
  rule_name: string | null
  reading_type: ReadingType
  occurrence_count: number
  generated_at: string
  last_occurrence_at: string
  notified_at: string | null
  acknowledged_by_name: string | null
  acknowledged_at: string | null
  reviewed_by_name: string | null
  reviewed_at: string | null
  review_note: string | null
  resolution_action: ResolutionAction | null
  /** "Gördüm" kişiye göre tutulur (Proje 3, B3) */
  seen_by_me: boolean
  seen_by: AlertSeenBy[]
  /** Doktor henüz ele almadı */
  waiting_doctor: boolean
  /** "Kendimi kötü hissediyorum" bildirildiyse en son zamanı */
  unwell_reported_at: string | null
  /** Aranacak numaralar: yakın ve doktor hastanın telefonunu, hasta ve yakın acil durum kişisini görür */
  patient_phone: string | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  can_report_unwell: boolean
  can_acknowledge: boolean
  can_take: boolean
  can_review: boolean
  can_resolve: boolean
}

/** GET /api/alerts/summary: menü rozeti (D5) */
export type AlertSummary = { open: number; urgent: number; unseen: number; needs_action: number; badge: number }

/** Uyarı listesi değiştiğinde (Gördüm / Ele al / Kapat) rozetin hemen yenilenmesi için yayınlanır. */
export const ALERTS_CHANGED_EVENT = 'dc-alerts-changed'

// ---------------------------------------------------------------- doktor ataması (B2 · DC-14)
export type DoctorAssignment = {
  assignment_id: number
  patient_id: number
  patient_name: string
  doctor_user_id: number
  doctor_name: string
  specialty: string | null
  status: 'ACTIVE' | 'ENDED'
  start_date: string
  end_date: string | null
  granted_by_name: string
}

export type AssignmentOptions = {
  patients: { patient_id: number; full_name: string; email: string }[]
  doctors: { doctor_user_id: number; full_name: string; specialty: string | null; institution: string | null }[]
}

// ---------------------------------------------------------------- doktor paneli (G2 · DC-15)
export type DoctorDashboardData = {
  totals: {
    patients: number
    open_alerts: number
    urgent_alerts: number
    awaiting_review: number
    under_review: number
    active_rules: number
    labs_awaiting_comment: number
  }
  patients: {
    patient_id: number
    full_name: string
    birth_date: string
    age: number
    assigned_since: string
    open_alerts: number
    urgent_alerts: number
    awaiting_review: number
    last_reading: {
      reading_type: ReadingType
      value_primary: number
      value_secondary: number | null
      unit: string
      measured_at: string
    } | null
    last_values: LastValue[]
    labs_awaiting_comment: number
  }[]
  pending_labs: PendingLab[]
}

// Proje 3 (D2): kartta her ölçüm türünün son değeri; o türde açık uyarı varsa flagged
export type LastValue = {
  reading_type: ReadingType
  value_primary: number
  value_secondary: number | null
  unit: string
  measured_at: string
  flagged: boolean
}

// Proje 3 (D6): yorum bekleyen tahlil
export type PendingLab = {
  lab_id: number
  patient_id: number
  patient_name: string
  test_name: string
  result_value: number
  unit: string
  ref_range_low: number | null
  ref_range_high: number | null
  out_of_range: boolean
  collected_at: string
}

// Proje 3 (D1): hasta dosyası özeti (yalnızca atanmış doktor)
export type PatientFileData = {
  patient_id: number
  full_name: string
  birth_date: string
  age: number
  gender: string | null
  height_cm: number
  phone: string | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  assigned_since: string
  last_values: LastValue[]
  open_alerts: number
  urgent_alerts: number
  awaiting_review: number
  unwell_reported: boolean
  labs_awaiting_comment: number
  recent_labs: PendingLab[]
  patient_rules_active: number
  caregivers: {
    full_name: string
    phone: string | null
    can_view_readings: boolean
    can_view_labs: boolean
    can_receive_alerts: boolean
    can_enter_readings: boolean
  }[]
}

// ---------------------------------------------------------------- doktor seçimi (Proje 3: CR-05, CR-06)
export type FollowUpArea = 'DIYABET' | 'HIPERTANSIYON' | 'KALP' | 'GENEL'
export type DoctorRequestStatus = 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'CANCELLED'

export type DoctorRequest = {
  request_id: number
  patient_id: number
  patient_name: string
  patient_age: number
  doctor_user_id: number
  doctor_name: string
  specialty: string | null
  follow_up_area: FollowUpArea | null
  follow_up_area_label: string | null
  patient_note: string | null
  status: DoctorRequestStatus
  response_note: string | null
  created_at: string
  responded_at: string | null
}

export type DoctorChooseOptions = {
  follow_up_area: FollowUpArea | null
  areas: { code: FollowUpArea; label: string; specialties: string[] }[]
  current_doctor: {
    doctor_user_id: number
    full_name: string
    specialty: string | null
    institution: string | null
    phone: string | null
    since: string
  } | null
  pending_request: DoctorRequest | null
  last_answer: DoctorRequest | null
  doctors: {
    doctor_user_id: number
    full_name: string
    specialty: string
    institution: string | null
    matches_area: boolean
  }[]
}
