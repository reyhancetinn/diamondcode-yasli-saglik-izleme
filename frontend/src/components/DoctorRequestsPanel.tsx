import { useCallback, useEffect, useState } from 'react'
import { ApiError, apiGet, apiPost, type DoctorRequest } from '../api/client'

// Proje 3 (CR-05): doktorun panelinde yanıt bekleyen takip talepleri.
// Kabul edilince hasta "Hastalarım"a eklenir; reddetmek için kısa bir gerekçe yazılır
// (hasta bu gerekçeyi görür). Talep kabul edilmeden hastanın sağlık verisi gösterilmez.

export default function DoctorRequestsPanel({ onAccepted }: { onAccepted: () => void }) {
  const [list, setList] = useState<DoctorRequest[] | null>(null)
  const [rejecting, setRejecting] = useState<number | null>(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    apiGet<DoctorRequest[]>('/doctor-requests?status=PENDING')
      .then(setList)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Talepler yüklenemedi.'))
  }, [])
  useEffect(load, [load])

  async function answer(id: number, accept: boolean) {
    setError(null)
    try {
      if (accept) await apiPost(`/doctor-requests/${id}/accept`)
      else await apiPost(`/doctor-requests/${id}/reject`, { reason })
      setRejecting(null)
      setReason('')
      load()
      if (accept) onAccepted()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    }
  }

  if (!list || list.length === 0) return error ? <p className="alert alert-error">{error}</p> : null
  return (
    <>
      <h2>Takip talepleri ({list.length})</h2>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="card-grid">
        {list.map((r) => (
          <article key={r.request_id} className="card card-warn">
            <h3>{r.patient_name}</h3>
            <p className="muted">
              {r.patient_age} yaş{r.follow_up_area_label ? ` · Takip alanı: ${r.follow_up_area_label}` : ''}
            </p>
            {r.patient_note && <p>“{r.patient_note}”</p>}
            {rejecting === r.request_id ? (
              <div className="request-form">
                <label htmlFor={`reason-${r.request_id}`}>Gerekçe (hasta görür)</label>
                <textarea id={`reason-${r.request_id}`} rows={2} maxLength={300} value={reason}
                  onChange={(e) => setReason(e.target.value)} placeholder="Örn. kontenjanım dolu, kardiyoloji önerilir" />
                <div className="card-actions">
                  <button type="button" className="btn btn-danger btn-small" disabled={reason.trim().length < 3}
                    onClick={() => answer(r.request_id, false)}>Reddet</button>
                  <button type="button" className="btn btn-light btn-small" onClick={() => setRejecting(null)}>Vazgeç</button>
                </div>
              </div>
            ) : (
              <div className="card-actions">
                <button type="button" className="btn btn-primary btn-small" onClick={() => answer(r.request_id, true)}>
                  Kabul et
                </button>
                <button type="button" className="btn btn-light btn-small" onClick={() => { setRejecting(r.request_id); setReason('') }}>
                  Reddet
                </button>
              </div>
            )}
          </article>
        ))}
      </div>
    </>
  )
}
