import type { PendingLab } from './client'

// Proje 3: panel ve hasta dosyasında sayı / referans aralığı gösterimi

export function num(n: number) {
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

export function refText(l: PendingLab) {
  if (l.ref_range_low !== null && l.ref_range_high !== null) return `${num(l.ref_range_low)}–${num(l.ref_range_high)}`
  if (l.ref_range_high !== null) return `≤ ${num(l.ref_range_high)}`
  if (l.ref_range_low !== null) return `≥ ${num(l.ref_range_low)}`
  return '—'
}
