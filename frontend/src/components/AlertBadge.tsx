import { useEffect, useState } from 'react'
import { ALERTS_CHANGED_EVENT, apiGet, type AlertSummary } from '../api/client'

// D5 (Proje 3): Menüdeki "Uyarılar" bağlantısının yanında sayaç rozeti.
// 30 saniyede bir /api/alerts/summary sorulur; sekme arka plandaysa sorulmaz.
// Doktor için: ele alınmayı bekleyen uyarılar. Hasta ve yakını için: henüz "Gördüm" demedikleri.
const POLL_MS = 30_000

export default function AlertBadge() {
  const [summary, setSummary] = useState<AlertSummary | null>(null)

  useEffect(() => {
    let alive = true
    const load = () => {
      if (document.visibilityState === 'hidden') return
      // Arka plan yenilemesi: oturumu uzatmaz (CR-09, FR-05)
      apiGet<AlertSummary>('/alerts/summary', { background: true })
        .then((s) => alive && setSummary(s))
        .catch(() => {
          /* rozet gösterilemezse menü yine çalışır */
        })
    }
    load()
    const timer = window.setInterval(load, POLL_MS)
    window.addEventListener(ALERTS_CHANGED_EVENT, load)
    document.addEventListener('visibilitychange', load)
    return () => {
      alive = false
      window.clearInterval(timer)
      window.removeEventListener(ALERTS_CHANGED_EVENT, load)
      document.removeEventListener('visibilitychange', load)
    }
  }, [])

  if (!summary || summary.badge === 0) return null
  const urgent = summary.urgent > 0
  return (
    <span
      className={`nav-badge${urgent ? ' nav-badge-urgent' : ''}`}
      aria-label={`${summary.badge} yeni uyarı${urgent ? ', acil uyarı var' : ''}`}
    >
      {summary.badge}
    </span>
  )
}
