import type { CaregiverPermissionKey, CaregiverPermissions } from '../api/client'

// Bakıcıya verilebilecek 4 izin (CR-11). Hepsi başlangıçta kapalıdır.
export const PERMISSION_ORDER: CaregiverPermissionKey[] = [
  'can_view_readings',
  'can_view_labs',
  'can_receive_alerts',
  'can_enter_readings',
]

export const PERMISSION_LABELS: Record<CaregiverPermissionKey, string> = {
  can_view_readings: 'Ölçümlerimi görebilsin',
  can_view_labs: 'Laboratuvar sonuçlarımı görebilsin',
  can_receive_alerts: 'Uyarıları alabilsin',
  can_enter_readings: 'Benim adıma ölçüm girebilsin',
}

// Bakıcı panelinde kısa başlıklar.
export const PERMISSION_SHORT: Record<CaregiverPermissionKey, string> = {
  can_view_readings: 'Ölçümleri görme',
  can_view_labs: 'Laboratuvar görme',
  can_receive_alerts: 'Uyarı alma',
  can_enter_readings: 'Ölçüm girme',
}

export const NO_PERMISSIONS: CaregiverPermissions = {
  can_view_readings: false,
  can_view_labs: false,
  can_receive_alerts: false,
  can_enter_readings: false,
}

// Paketler yalnızca formu doldurur. Hasta seçimlerini kaydetmeden önce değiştirebilir.
const follow = { ...NO_PERMISSIONS, can_view_readings: true, can_receive_alerts: true }
const support = { ...follow, can_enter_readings: true }

export const PERMISSION_PACKAGES = [
  { id: 'none', label: 'Tümü kapalı', permissions: NO_PERMISSIONS },
  { id: 'follow', label: 'Sadece takip', permissions: follow },
  { id: 'support', label: 'Ölçüm desteği', permissions: support },
  { id: 'full', label: 'Tam bakım', permissions: { ...support, can_view_labs: true } },
]
