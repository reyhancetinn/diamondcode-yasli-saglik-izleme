import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError, apiGet,
  type AccessiblePatient, type AlertItem, type AlertSeverity, type AlertStatus, type Reading, type ReadingType,
} from '../api/client'
import { READING_LABELS, READING_ORDER } from '../api/readingTypes'
import ReadingsChart from '../components/ReadingsChart'

// G1: Hasta paneli (FR-40). Son değerler, 7 günlük grafik (ölçüm türü seçilerek),
// son uyarılar ve hızlı ölçüm girişi tek ekranda. Büyük yazı, yüksek kontrast (NFR-20/21).

const SEVERITY_LABEL: Record<AlertSeverity, string> = { INFO: 'Bilgi', WARNING: 'Uyarı', URGENT: 'Acil' }
const STATUS_LABEL: Record<AlertStatus, string> = {
  NEW: 'Yeni',
  NOTIFIED: 'Bildirildi',
  ACKNOWLEDGED: 'Görüldü',
  UNDER_REVIEW: 'İncelemede',
  RESOLVED: 'Çözüldü',
}
const MAX_ALERTS = 5

function formatLatest(r: Reading) {
  const v = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))
  return r.reading_type === 'BP' && r.value_secondary !== null
    ? `${v(r.value_primary)} / ${v(r.value_secondary)}`
    : v(r.value_primary)
}

export default function PatientDashboard() {
  const [patient, setPatient] = useState<AccessiblePatient | null>(null)
  const [readings, setReadings] = useState<Reading[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [type, setType] = useState<ReadingType>('GLUCOSE')

  const [alerts, setAlerts] = useState<AlertItem[] | null>(null)
  const [alertsNote, setAlertsNote] = useState<string | null>(null)

  // Hasta kendi kaydını /patients/accessible listesinden bulur (hastada tek kayıt döner).
  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((list) => {
        if (list.length === 0) throw new ApiError(404, 'Hasta profiliniz bulunamadı.')
        setPatient(list[0])
        return apiGet<Reading[]>(`/patients/${list[0].patient_id}/readings?days=7`)
      })
      .then(setReadings)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Ölçümler yüklenemedi.'))
  }, [])

  // Uyarı Merkezi (Elif · D3) hazır değilse panel yine çalışır.
  useEffect(() => {
    apiGet<AlertItem[]>('/alerts')
      .then((list) => setAlerts(list))
      .catch((err) => {
        setAlerts([])
        setAlertsNote(
          err instanceof ApiError && err.status === 404
            ? 'Uyarı Merkezi henüz hazır değil.'
            : 'Uyarılar şu anda yüklenemedi.',
        )
      })
  }, [])

  const active = useMemo(() => (readings ?? []).filter((r) => r.status === 'ACTIVE'), [readings])
  const latestByType = useMemo(() => {
    const map = new Map<ReadingType, Reading>()
    // Liste yeniden eskiye sıralı geliyor; ilk görülen en son ölçümdür.
    for (const r of active) if (!map.has(r.reading_type)) map.set(r.reading_type, r)
    return map
  }, [active])

  const selected = useMemo(() => active.filter((r) => r.reading_type === type), [active, type])
  const openAlerts = (alerts ?? []).filter((a) => a.status !== 'RESOLVED')
  const hasUrgent = openAlerts.some((a) => a.severity === 'URGENT')

  if (error) return <p className="alert alert-error" role="alert">{error}</p>
  if (!patient || readings === null) return <p>Yükleniyor…</p>

  return (
    <section>
      <div className="dash-head">
        <h2>Son değerleriniz</h2>
        <Link className="btn btn-primary btn-big" to="/olcumler">
          + Yeni ölçüm gir
        </Link>
      </div>

      <div className="stat-grid">
        {READING_ORDER.map((t) => {
          const r = latestByType.get(t)
          return (
            <button
              key={t}
              type="button"
              className={`stat-card stat-button ${type === t ? 'stat-selected' : ''}`}
              aria-pressed={type === t}
              onClick={() => setType(t)}
            >
              <span className="stat-label">{READING_LABELS[t]}</span>
              {r ? (
                <>
                  <strong className="stat-value">
                    {formatLatest(r)} <small>{r.unit}</small>
                  </strong>
                  <span className="hint">{new Date(r.measured_at + 'Z').toLocaleString('tr-TR')}</span>
                </>
              ) : (
                <span className="muted">Son 7 günde ölçüm yok</span>
              )}
            </button>
          )
        })}
      </div>

      <h2>Son 7 gün · {READING_LABELS[type]}</h2>
      <ReadingsChart
        readings={selected}
        days={7}
        unit={selected[0]?.unit ?? ''}
        isBp={type === 'BP'}
        label={READING_LABELS[type]}
      />

      <h2>Açık uyarılar{alerts && alerts.length > 0 ? ` (${openAlerts.length})` : ''}</h2>
      {alerts === null && <p>Yükleniyor…</p>}
      {alertsNote && <p className="alert alert-ok">{alertsNote}</p>}
      {alerts && !alertsNote && alerts.length === 0 && <p className="alert alert-ok">Uyarınız yok.</p>}
      {alerts && alerts.length > 0 && (
        <ul className="alert-list">
          {alerts.slice(0, MAX_ALERTS).map((a) => (
            <li key={a.alert_id} className={`alert-item sev-${a.severity.toLowerCase()}`}>
              <div className="alert-top">
                <strong>{SEVERITY_LABEL[a.severity]}</strong>
                <span className="badge badge-status">{STATUS_LABEL[a.status]}</span>
                {a.occurrence_count && a.occurrence_count > 1 && <span className="muted">{a.occurrence_count} kez</span>}
              </div>
              <p>{a.message}</p>
              {a.generated_at && (
                <span className="hint">{new Date(a.generated_at + 'Z').toLocaleString('tr-TR')}</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {hasUrgent && (
        <p className="alert alert-error" role="alert">
          Bu bilgi tanı değildir. Acil durum hissediyorsanız 112&apos;yi arayın; sistem müdahale garantisi vermez.
        </p>
      )}
    </section>
  )
}
