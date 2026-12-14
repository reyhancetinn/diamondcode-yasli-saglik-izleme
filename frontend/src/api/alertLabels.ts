import type { AlertSeverity, AlertStatus, RuleApproval } from './client'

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

/** Backend UTC zaman damgası ("2026-12-14T10:00:00") -> yerel tarih/saat */
export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  return new Date(value.endsWith('Z') ? value : value + 'Z').toLocaleString('tr-TR')
}
