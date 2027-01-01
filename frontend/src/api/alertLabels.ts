import type { AlertDetail, AlertSeverity, AlertStatus, ResolutionAction, RuleApproval } from './client'

// Uyarı ve kural durumlarının Türkçe adları (Uyarı Merkezi, doktor paneli, kural ekranı).
export const SEVERITY_LABEL: Record<AlertSeverity, string> = { INFO: 'Bilgi', WARNING: 'Uyarı', URGENT: 'Acil' }

export const ALERT_STATUS_LABEL: Record<AlertStatus, string> = {
  NEW: 'Yeni',
  NOTIFIED: 'Bildirildi',
  ACKNOWLEDGED: 'Görüldü',
  UNDER_REVIEW: 'İncelemede',
  RESOLVED: 'Kapatıldı',
}

export const RULE_STATUS_LABEL: Record<RuleApproval, string> = {
  DRAFT: 'Taslak',
  CLINICALLY_VALIDATED: 'Klinik onaylı',
  ACTIVE: 'Aktif',
  RETIRED: 'Kullanım dışı',
}

/** Doktorun kapatırken seçtiği aksiyonlar (Proje 3, D3) */
export const RESOLUTION_LABEL: Record<ResolutionAction, string> = {
  PATIENT_CALLED: 'Hasta arandı',
  MEDICATION_ADJUSTED: 'İlaç düzenlendi',
  APPOINTMENT_GIVEN: 'Randevu verildi',
  REFERRED_EMERGENCY: 'Acile yönlendirildi',
  FALSE_ALARM: 'Yanlış alarm',
  OTHER: 'Diğer',
  READING_VOIDED: 'Ölçüm iptal edildi',
}

/**
 * Uyarının durumu, ekrana bakan kişiye göre sade bir cümleyle.
 * Veritabanındaki durumlar (NOTIFIED, ACKNOWLEDGED...) aynen kalır; ekranda İngilizce terim görünmez.
 */
export function alertStateText(a: AlertDetail, viewerIsDoctor: boolean): string {
  if (a.status === 'RESOLVED') return 'Kapatıldı'
  if (a.status === 'UNDER_REVIEW') return viewerIsDoctor ? 'İnceleniyor' : 'Doktorunuz inceliyor'
  if (a.status === 'NEW') return 'Yeni'
  return viewerIsDoctor ? 'İşlem bekliyor' : 'Doktorunuz henüz bakmadı'
}

const ROLE_SHORT: Record<string, string> = { HASTA: 'hasta', BAKICI: 'yakını', DOKTOR: 'doktor' }
export function roleShort(role: string): string {
  return ROLE_SHORT[role] ?? role
}

/** Backend UTC zaman damgası ("2026-12-14T10:00:00") -> yerel tarih/saat */
export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  return new Date(value.endsWith('Z') ? value : value + 'Z').toLocaleString('tr-TR')
}
