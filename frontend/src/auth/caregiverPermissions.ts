import type { CaregiverPermissionKey, CaregiverPermissions } from '../api/client'

// Bakıcıya verilebilecek 5 izin (Diamond Code, karar 5). Hepsi başlangıçta kapalıdır.
export const PERMISSION_ORDER: CaregiverPermissionKey[] = [
  'can_view_readings',
  'can_view_ecg',
  'can_view_labs',
  'can_receive_alerts',
  'can_enter_readings',
]

export const PERMISSION_LABELS: Record<CaregiverPermissionKey, string> = {
  can_view_readings: 'Ölçümlerimi görebilsin',
  can_view_ecg: 'EKG kayıtlarımı görebilsin',
  can_view_labs: 'Laboratuvar sonuçlarımı görebilsin',
  can_receive_alerts: 'Uyarıları alabilsin',
  can_enter_readings: 'Benim adıma ölçüm girebilsin',
}

// Bakıcı panelinde kısa başlıklar.
export const PERMISSION_SHORT: Record<CaregiverPermissionKey, string> = {
  can_view_readings: 'Ölçümleri görme',
  can_view_ecg: 'EKG görme',
  can_view_labs: 'Laboratuvar görme',
  can_receive_alerts: 'Uyarı alma',
  can_enter_readings: 'Ölçüm girme',
}

export const NO_PERMISSIONS: CaregiverPermissions = {
  can_view_readings: false,
  can_view_ecg: false,
  can_view_labs: false,
  can_receive_alerts: false,
  can_enter_readings: false,
}
