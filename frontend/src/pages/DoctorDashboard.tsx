import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, type DoctorDashboardData } from '../api/client'
import { formatTime } from '../api/alertLabels'
import { READING_LABELS } from '../api/readingTypes'

// G2: Doktor paneli (FR-41, FR-42). Yalnızca doktora atanmış hastalar listelenir.
// Hastanın ölçümleri ve laboratuvar sonuçları ilgili sayfalarda o hasta seçili açılır.

function value(n: number) {
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

export default function DoctorDashboard() {
  const [data, setData] = useState<DoctorDashboardData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    apiGet<DoctorDashboardData>('/doctor/dashboard')
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Panel yüklenemedi.'))
  }, [])

  if (error) return <p className="alert alert-error" role="alert">{error}</p>
  if (!data) return <p>Yükleniyor…</p>

  const t = data.totals
  return (
    <section>
      <div className="stat-grid">
        <div className="stat-card">
          <span className="stat-label">Atanmış hasta</span>
          <strong className="stat-value">{t.patients}</strong>
        </div>
        <Link to="/uyarilar" className={`stat-card stat-button ${t.urgent_alerts > 0 ? 'stat-bad' : t.open_alerts > 0 ? 'stat-warn' : ''}`}>
          <span className="stat-label">Açık uyarı</span>
          <strong className="stat-value">{t.open_alerts}</strong>
          {t.urgent_alerts > 0 && <span className="hint">{t.urgent_alerts} acil</span>}
        </Link>
        <Link to="/uyarilar" className={`stat-card stat-button ${t.awaiting_review > 0 ? 'stat-warn' : ''}`}>
          <span className="stat-label">Ele almanızı bekleyen</span>
          <strong className="stat-value">{t.awaiting_review}</strong>
          {t.under_review > 0 && <span className="hint">{t.under_review} incelemede</span>}
        </Link>
        <Link to="/kurallar" className="stat-card stat-button">
          <span className="stat-label">Aktif kural</span>
          <strong className="stat-value">{t.active_rules}</strong>
        </Link>
      </div>

      <h2>Hastalarım</h2>
      {data.patients.length === 0 && (
        <p className="alert alert-ok">Size atanmış hasta yok. Atamayı yönetici yapar.</p>
      )}
      <div className="card-grid">
        {data.patients.map((p) => (
          <article key={p.patient_id} className={`card ${p.urgent_alerts > 0 ? 'card-urgent' : p.open_alerts > 0 ? 'card-warn' : ''}`}>
            <h3>{p.full_name}</h3>
            <p className="muted">{p.age} yaş · {new Date(p.assigned_since + 'T00:00:00').toLocaleDateString('tr-TR')} tarihinden beri</p>
            <p>
              {p.open_alerts === 0 ? (
                <span className="badge badge-ok">Açık uyarı yok</span>
              ) : (
                <span className={`badge ${p.urgent_alerts > 0 ? 'badge-error' : 'badge-warn'}`}>
                  {p.open_alerts} açık uyarı{p.urgent_alerts > 0 ? ` · ${p.urgent_alerts} acil` : ''}
                </span>
              )}
              {p.awaiting_review > 0 && <span className="badge badge-status"> {p.awaiting_review} inceleme bekliyor</span>}
            </p>
            <p>
              Son ölçüm:{' '}
              {p.last_reading ? (
                <>
                  <strong>
                    {READING_LABELS[p.last_reading.reading_type]}{' '}
                    {value(p.last_reading.value_primary)}
                    {p.last_reading.value_secondary !== null && ` / ${value(p.last_reading.value_secondary)}`}{' '}
                    {p.last_reading.unit}
                  </strong>
                  <br />
                  <span className="hint">{formatTime(p.last_reading.measured_at)}</span>
                </>
              ) : (
                <span className="muted">yok</span>
              )}
            </p>
            <div className="card-actions">
              <Link className="btn btn-primary btn-small" to={`/olcumler?hasta=${p.patient_id}`}>Ölçümler</Link>
              <Link className="btn btn-light btn-small" to={`/laboratuvar?hasta=${p.patient_id}`}>Laboratuvar</Link>
              {p.open_alerts > 0 && <Link className="btn btn-light btn-small" to={`/uyarilar?hasta=${p.patient_id}`}>Uyarılar</Link>}
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}
