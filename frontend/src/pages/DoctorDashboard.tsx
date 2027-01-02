import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, type DoctorDashboardData } from '../api/client'
import { num, refText } from '../api/labFormat'
import DoctorRequestsPanel from '../components/DoctorRequestsPanel'
import { LastValues } from '../components/LastValues'

// G2: Doktor paneli (FR-41, FR-42). Yalnızca doktora atanmış hastalar listelenir.
// Proje 3: hasta kartında her türün son değeri (D2), yorum bekleyen tahliller (D6);
// karta tıklayınca hasta dosyası açılır (D1).

export default function DoctorDashboard() {
  const [data, setData] = useState<DoctorDashboardData | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    apiGet<DoctorDashboardData>('/doctor/dashboard')
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Panel yüklenemedi.'))
  }, [])
  useEffect(load, [load])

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
        <a href="#yorum-bekleyen" className={`stat-card stat-button ${t.labs_awaiting_comment > 0 ? 'stat-warn' : ''}`}>
          <span className="stat-label">Yorum bekleyen tahlil</span>
          <strong className="stat-value">{t.labs_awaiting_comment}</strong>
        </a>
        <Link to="/kurallar" className="stat-card stat-button">
          <span className="stat-label">Aktif kural</span>
          <strong className="stat-value">{t.active_rules}</strong>
        </Link>
      </div>

      {/* Proje 3 (CR-05): hastaların takip talepleri */}
      <DoctorRequestsPanel onAccepted={load} />

      <h2>Hastalarım</h2>
      {data.patients.length === 0 && (
        <p className="alert alert-ok">Henüz hastanız yok. Hastalar sizi “Doktorum” sayfasından seçip takip talebi gönderir.</p>
      )}
      <div className="card-grid">
        {data.patients.map((p) => (
          <article key={p.patient_id} className={`card ${p.urgent_alerts > 0 ? 'card-urgent' : p.open_alerts > 0 ? 'card-warn' : ''}`}>
            <h3><Link to={`/hasta/${p.patient_id}`}>{p.full_name}</Link></h3>
            <p className="muted">{p.age} yaş · {new Date(p.assigned_since + 'T00:00:00').toLocaleDateString('tr-TR')} tarihinden beri</p>
            <p>
              {p.open_alerts === 0 ? (
                <span className="badge badge-ok">Açık uyarı yok</span>
              ) : (
                <span className={`badge ${p.urgent_alerts > 0 ? 'badge-error' : 'badge-warn'}`}>
                  {p.open_alerts} açık uyarı{p.urgent_alerts > 0 ? ` · ${p.urgent_alerts} acil` : ''}
                </span>
              )}
              {p.awaiting_review > 0 && <span className="badge badge-status"> {p.awaiting_review} ele alınmayı bekliyor</span>}
              {p.labs_awaiting_comment > 0 && <span className="badge badge-status"> {p.labs_awaiting_comment} tahlil yorum bekliyor</span>}
            </p>
            <LastValues values={p.last_values} />
            <div className="card-actions">
              <Link className="btn btn-primary btn-small" to={`/hasta/${p.patient_id}`}>Hasta dosyası</Link>
              {p.open_alerts > 0 && <Link className="btn btn-light btn-small" to={`/hasta/${p.patient_id}?sekme=uyarilar`}>Uyarılar</Link>}
            </div>
          </article>
        ))}
      </div>

      <h2 id="yorum-bekleyen">Yorum bekleyen tahliller ({t.labs_awaiting_comment})</h2>
      {data.pending_labs.length === 0 ? (
        <p className="alert alert-ok">Yorum bekleyen tahlil yok.</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr><th>Hasta</th><th>Tahlil</th><th>Sonuç</th><th>Referans</th><th>Tarih</th><th></th></tr>
          </thead>
          <tbody>
            {data.pending_labs.map((l) => (
              <tr key={l.lab_id} className={l.out_of_range ? 'row-out' : ''}>
                <td>{l.patient_name}</td>
                <td>{l.test_name}</td>
                <td><strong>{num(l.result_value)}</strong> {l.unit}{l.out_of_range && <span className="badge badge-error"> referans dışı</span>}</td>
                <td>{refText(l)}</td>
                <td>{new Date(l.collected_at + 'T00:00:00').toLocaleDateString('tr-TR')}</td>
                <td><Link className="btn btn-light btn-small" to={`/hasta/${l.patient_id}?sekme=tahliller`}>Yorum yaz</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {t.labs_awaiting_comment > data.pending_labs.length && (
        <p className="hint">En yeni {data.pending_labs.length} tahlil gösteriliyor; tümü hasta dosyalarında.</p>
      )}
    </section>
  )
}
