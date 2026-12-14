import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError, apiGet, apiPost, type AssignmentOptions, type DoctorAssignment } from '../api/client'

// D4 / B2: Yönetici · Doktor atamaları (FR-10, FR-12, BR-26).
// Doktor atamasını yalnızca yönetici yapar ve sonlandırır. Atama bitince doktor hastanın
// verisini göremez. Yönetici burada yalnızca ad / e-posta görür, sağlık verisi görmez (BR-27).

const fmtDate = (d: string | null) => (d ? new Date(d + 'T00:00:00').toLocaleDateString('tr-TR') : '—')

export default function AdminAssignmentsPage() {
  const [rows, setRows] = useState<DoctorAssignment[] | null>(null)
  const [options, setOptions] = useState<AssignmentOptions | null>(null)
  const [showEnded, setShowEnded] = useState(false)
  const [patientId, setPatientId] = useState('')
  const [doctorId, setDoctorId] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null)

  const load = useCallback(() => {
    setError(null)
    apiGet<DoctorAssignment[]>(`/admin/assignments?only_active=${!showEnded}`)
      .then(setRows)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Atamalar yüklenemedi.'))
  }, [showEnded])

  useEffect(load, [load])
  useEffect(() => {
    apiGet<AssignmentOptions>('/admin/assignments/options')
      .then(setOptions)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta ve doktor listesi yüklenemedi.'))
  }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!patientId || !doctorId) {
      setFormError('Hasta ve doktor seçin.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const a = await apiPost<DoctorAssignment>('/admin/assignments', {
        patient_id: Number(patientId),
        doctor_user_id: Number(doctorId),
      })
      setNotice(`${a.doctor_name}, ${a.patient_name} adlı hastaya atandı.`)
      setPatientId('')
      setDoctorId('')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Atama yapılamadı.')
    } finally {
      setBusy(false)
    }
  }

  async function end(a: DoctorAssignment) {
    if (!window.confirm(`${a.doctor_name} ile ${a.patient_name} arasındaki atama sonlandırılsın mı? Doktor bu hastanın verilerini artık göremez.`)) return
    setBusyId(a.assignment_id)
    setError(null)
    setNotice(null)
    try {
      await apiPost<DoctorAssignment>(`/admin/assignments/${a.assignment_id}/end`)
      setNotice('Atama sonlandırıldı.')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Atama sonlandırılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section>
      <h1>Doktor atamaları</h1>
      <p className="muted">
        Hastaya doktor atayın veya atamayı sonlandırın. Atanan doktor hastanın ölçüm, laboratuvar ve uyarılarını görür;
        atama sonlanınca bu erişim kapanır.
      </p>

      <form className="form-card card" onSubmit={submit} noValidate>
        <h2>Yeni atama</h2>
        <label htmlFor="as-patient">Hasta</label>
        <select id="as-patient" value={patientId} onChange={(e) => { setPatientId(e.target.value); setFormError(null) }}>
          <option value="">Hasta seçin</option>
          {options?.patients.map((p) => (
            <option key={p.patient_id} value={p.patient_id}>{p.full_name} ({p.email})</option>
          ))}
        </select>
        <label htmlFor="as-doctor">Doktor</label>
        <select id="as-doctor" value={doctorId} onChange={(e) => { setDoctorId(e.target.value); setFormError(null) }}>
          <option value="">Doktor seçin</option>
          {options?.doctors.map((d) => (
            <option key={d.doctor_user_id} value={d.doctor_user_id}>
              {d.full_name}{d.specialty ? ` · ${d.specialty}` : ''}{d.institution ? ` · ${d.institution}` : ''}
            </option>
          ))}
        </select>
        {formError && <p className="field-error">{formError}</p>}
        <p className="hint">Listede yalnızca hesabı onaylanmış hastalar ve doktorlar görünür.</p>
        <button type="submit" className="btn btn-primary" disabled={busy}>Doktoru ata</button>
      </form>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      <div className="dash-head">
        <h2>{showEnded ? 'Tüm atamalar' : 'Aktif atamalar'}</h2>
        <label className="checkbox perm-item">
          <input type="checkbox" checked={showEnded} onChange={(e) => setShowEnded(e.target.checked)} />
          Sonlanan atamaları da göster
        </label>
      </div>

      {rows === null && !error && <p>Yükleniyor…</p>}
      {rows && rows.length === 0 && <p className="alert alert-ok">Atama yok.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Hasta</th>
                <th>Doktor</th>
                <th>Başlangıç</th>
                <th>Durum</th>
                <th>Atayan</th>
                <th>İşlem</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.assignment_id}>
                  <td>{a.patient_name}</td>
                  <td>{a.doctor_name}{a.specialty && <><br /><span className="hint">{a.specialty}</span></>}</td>
                  <td>{fmtDate(a.start_date)}</td>
                  <td>
                    {a.status === 'ACTIVE'
                      ? <span className="badge badge-ok">Aktif</span>
                      : <span className="badge badge-status">Sonlandı · {fmtDate(a.end_date)}</span>}
                  </td>
                  <td>{a.granted_by_name}</td>
                  <td className="actions">
                    {a.status === 'ACTIVE' && (
                      <button type="button" className="btn btn-danger btn-small" disabled={busyId === a.assignment_id}
                        onClick={() => end(a)}>
                        Sonlandır
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
