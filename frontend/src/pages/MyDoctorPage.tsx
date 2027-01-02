import { useCallback, useEffect, useState } from 'react'
import { ApiError, apiGet, apiPost, apiPut, type DoctorChooseOptions, type FollowUpArea } from '../api/client'

// Proje 3 (CR-05, CR-06): "Doktorum". Hasta sorumlu doktorunu görür ve takip alanına
// (Diyabet / Hipertansiyon / Kalp / Genel) uygun doktorlar arasından birine takip talebi
// gönderir. Doktor kabul edince hastanın tek sorumlu doktoru olur; önceki doktorun
// erişimi biter. Talep kabul edilmeden doktor hiçbir sağlık verisini görmez.

function day(d: string) {
  return new Date(d.length === 10 ? d + 'T00:00:00' : d.replace(' ', 'T') + 'Z').toLocaleDateString('tr-TR')
}

export default function MyDoctorPage() {
  const [data, setData] = useState<DoctorChooseOptions | null>(null)
  const [showAll, setShowAll] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [choosing, setChoosing] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    apiGet<DoctorChooseOptions>(`/doctor-requests/options${showAll ? '?tumu=true' : ''}`)
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Sayfa yüklenemedi.'))
  }, [showAll])
  useEffect(load, [load])

  async function setArea(area: FollowUpArea) {
    setError(null)
    try {
      await apiPut('/doctor-requests/area', { follow_up_area: area })
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Takip alanı kaydedilemedi.')
    }
  }

  async function send(doctorUserId: number) {
    setBusy(true)
    setError(null)
    try {
      await apiPost('/doctor-requests', { doctor_user_id: doctorUserId, note: note.trim() || null })
      setNotice('Talebiniz doktora iletildi. Doktor kabul edince sorumlu doktorunuz olacak.')
      setChoosing(null)
      setNote('')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Talep gönderilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel(requestId: number) {
    setError(null)
    try {
      await apiPost(`/doctor-requests/${requestId}/cancel`)
      setNotice('Talebiniz geri çekildi.')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Talep geri çekilemedi.')
    }
  }

  if (error && !data) return <p className="alert alert-error" role="alert">{error}</p>
  if (!data) return <p>Yükleniyor…</p>

  const cur = data.current_doctor
  const pending = data.pending_request
  const last = data.last_answer
  const areaLabel = data.areas.find((a) => a.code === data.follow_up_area)

  return (
    <section>
      <h1>Doktorum</h1>
      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      <article className="card doctor-card">
        <h2>Sorumlu doktorunuz</h2>
        {cur ? (
          <>
            <p className="doctor-name">{cur.full_name}</p>
            <p className="muted">
              {cur.specialty}{cur.institution ? ` · ${cur.institution}` : ''} · {day(cur.since)} tarihinden beri
            </p>
            {cur.phone && <p><a className="btn btn-light btn-small" href={`tel:${cur.phone}`}>Doktorumu ara</a></p>}
            <p className="hint">Uyarılarınız bu doktora gider ve onları o ele alır.</p>
          </>
        ) : (
          <p className="alert alert-warn">Henüz sorumlu doktorunuz yok. Aşağıdan bir doktor seçip takip talebi gönderin.</p>
        )}
      </article>

      {pending && (
        <article className="card card-warn">
          <h2>Yanıt bekleyen talebiniz</h2>
          <p>
            <strong>{pending.doctor_name}</strong> ({pending.specialty}) · {day(pending.created_at)} tarihinde gönderildi
          </p>
          {pending.patient_note && <p className="muted">Notunuz: {pending.patient_note}</p>}
          <button type="button" className="btn btn-light btn-small" onClick={() => cancel(pending.request_id)}>
            Talebi geri çek
          </button>
        </article>
      )}
      {!pending && last && last.status === 'REJECTED' && (
        <p className="alert alert-warn">
          {last.doctor_name} talebinizi kabul edemedi{last.response_note ? `: “${last.response_note}”` : '.'} Başka bir doktor seçebilirsiniz.
        </p>
      )}

      <h2>Takip alanınız</h2>
      <p className="muted">Size uygun uzmanlıktaki doktorları göstermek için kullanılır.</p>
      <div className="filter-row" role="radiogroup" aria-label="Takip alanı">
        {data.areas.map((a) => (
          <button key={a.code} type="button" role="radio" aria-checked={data.follow_up_area === a.code}
            className={`btn btn-small ${data.follow_up_area === a.code ? 'btn-primary' : 'btn-light'}`}
            onClick={() => setArea(a.code)}>
            {a.label}
          </button>
        ))}
      </div>
      {areaLabel && <p className="hint">{areaLabel.label} için uygun uzmanlıklar: {areaLabel.specialties.join(', ')}</p>}

      <div className="dash-head">
        <h2>{pending ? 'Doktorlar' : cur ? 'Doktor değiştir' : 'Doktor seç'}</h2>
        {data.follow_up_area && (
          <label className="hint">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Tüm doktorları göster
          </label>
        )}
      </div>
      {data.doctors.length === 0 && <p className="alert alert-ok">Bu alanda kayıtlı doktor yok. “Tüm doktorları göster”i deneyin.</p>}
      <div className="card-grid">
        {data.doctors.map((d) => {
          const isCurrent = cur?.doctor_user_id === d.doctor_user_id
          return (
            <article key={d.doctor_user_id} className="card">
              <h3>{d.full_name}</h3>
              <p className="muted">{d.specialty}{d.institution ? ` · ${d.institution}` : ''}</p>
              {data.follow_up_area && (d.matches_area
                ? <span className="badge badge-ok">{areaLabel?.label} için uygun</span>
                : <span className="badge badge-status">Farklı uzmanlık</span>)}
              {isCurrent ? (
                <p><span className="badge badge-ok">Şu anki doktorunuz</span></p>
              ) : choosing === d.doctor_user_id ? (
                <div className="request-form">
                  <label htmlFor={`note-${d.doctor_user_id}`}>Doktora kısa not (isteğe bağlı)</label>
                  <textarea id={`note-${d.doctor_user_id}`} rows={2} maxLength={300} value={note}
                    onChange={(e) => setNote(e.target.value)} placeholder="Örn. şekerim son haftalarda yüksek çıkıyor" />
                  <div className="card-actions">
                    <button type="button" className="btn btn-primary btn-small" disabled={busy} onClick={() => send(d.doctor_user_id)}>
                      Talebi gönder
                    </button>
                    <button type="button" className="btn btn-light btn-small" onClick={() => setChoosing(null)}>Vazgeç</button>
                  </div>
                </div>
              ) : (
                <div className="card-actions">
                  <button type="button" className="btn btn-primary btn-small" disabled={!!pending}
                    title={pending ? 'Önce bekleyen talebinizi geri çekin' : undefined}
                    onClick={() => { setChoosing(d.doctor_user_id); setNote('') }}>
                    Takip talebi gönder
                  </button>
                </div>
              )}
            </article>
          )
        })}
      </div>
      {cur && (
        <p className="hint">
          Yeni doktor talebinizi kabul ederse sorumlu doktorunuz değişir; önceki doktorunuz verilerinizi artık göremez.
        </p>
      )}
    </section>
  )
}
