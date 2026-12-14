import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError, apiGet, apiPost, type AccessiblePatient, type LabResult } from '../api/client'
import { useAuth } from '../auth/AuthContext'

// DC-10: Laboratuvar sonuçları (FR-38, FR-39).
// Giriş yalnızca atanmış doktora açıktır; liste hasta, atanmış doktor ve
// laboratuvar görme izinli bakıcı tarafından görülebilir (backend de zorlar).

function fmtDate(iso: string) {
  return new Date(iso + 'T00:00:00').toLocaleDateString('tr-TR')
}

function refText(lo: number | null, hi: number | null) {
  if (lo == null && hi == null) return '—'
  return `${lo ?? '…'} – ${hi ?? '…'}`
}

export default function LabsPage() {
  const { user } = useAuth()
  const [patients, setPatients] = useState<AccessiblePatient[] | null>(null)
  const [patientId, setPatientId] = useState<number | null>(null)
  const [labs, setLabs] = useState<LabResult[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const canEnter = user?.role === 'DOKTOR' // sonucu yalnızca atanmış doktor girer

  // form
  const [testName, setTestName] = useState('')
  const [value, setValue] = useState('')
  const [unit, setUnit] = useState('')
  const [collectedAt, setCollectedAt] = useState('')
  const [source, setSource] = useState('')
  const [refLow, setRefLow] = useState('')
  const [refHigh, setRefHigh] = useState('')
  const [comment, setComment] = useState('')

  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((list) => {
        setPatients(list)
        // Doktor panelinden gelindiyse (?hasta=ID) o hasta seçili açılır (G2).
        const wanted = Number(new URLSearchParams(window.location.search).get('hasta'))
        const preselect = list.find((p) => p.patient_id === wanted) ?? list[0]
        if (preselect) setPatientId(preselect.patient_id)
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta listesi yüklenemedi.'))
  }, [])

  const loadLabs = useCallback(() => {
    if (patientId == null) return
    setError(null)
    apiGet<LabResult[]>(`/patients/${patientId}/labs`)
      .then(setLabs)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Sonuçlar yüklenemedi.'))
  }, [patientId])

  useEffect(loadLabs, [loadLabs])

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (patientId == null) return
    setError(null)
    setNotice(null)
    const body: Record<string, unknown> = {
      test_name: testName.trim(),
      result_value: Number(value),
      unit: unit.trim(),
      collected_at: collectedAt,
      source: source.trim(),
    }
    if (refLow.trim()) body.ref_range_low = Number(refLow)
    if (refHigh.trim()) body.ref_range_high = Number(refHigh)
    if (comment.trim()) body.doctor_comment = comment.trim()

    setBusy(true)
    try {
      await apiPost<LabResult>(`/patients/${patientId}/labs`, body)
      setNotice('Laboratuvar sonucu kaydedildi.')
      setTestName('')
      setValue('')
      setUnit('')
      setRefLow('')
      setRefHigh('')
      setComment('')
      loadLabs()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sonuç kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  if (patients === null && !error) return <p>Yükleniyor…</p>
  if (patients && patients.length === 0)
    return (
      <section>
        <h1>Laboratuvar sonuçları</h1>
        <p className="alert alert-ok">Görüntüleyebileceğiniz bir hasta yok.</p>
      </section>
    )

  return (
    <section>
      <h1>Laboratuvar sonuçları</h1>

      {patients && patients.length > 1 && (
        <p>
          <label>
            Hasta:{' '}
            <select value={patientId ?? ''} onChange={(e) => setPatientId(Number(e.target.value))}>
              {patients.map((p) => (
                <option key={p.patient_id} value={p.patient_id}>
                  {p.full_name}
                </option>
              ))}
            </select>
          </label>
        </p>
      )}

      {canEnter && (
        <form className="form-card" onSubmit={submit}>
          <h2>Yeni sonuç</h2>
          <label>
            Test adı
            <input value={testName} onChange={(e) => setTestName(e.target.value)} maxLength={60} required />
          </label>
          <div className="radio-group">
            <label>
              Değer
              <input type="number" step="any" value={value} onChange={(e) => setValue(e.target.value)} required />
            </label>
            <label>
              Birim
              <input value={unit} onChange={(e) => setUnit(e.target.value)} maxLength={20} required />
            </label>
          </div>
          <div className="radio-group">
            <label>
              Referans alt (ops.)
              <input type="number" step="any" value={refLow} onChange={(e) => setRefLow(e.target.value)} />
            </label>
            <label>
              Referans üst (ops.)
              <input type="number" step="any" value={refHigh} onChange={(e) => setRefHigh(e.target.value)} />
            </label>
          </div>
          <label>
            Numune tarihi
            <input type="date" value={collectedAt} onChange={(e) => setCollectedAt(e.target.value)} required />
          </label>
          <label>
            Kaynak (laboratuvar)
            <input value={source} onChange={(e) => setSource(e.target.value)} maxLength={120} required />
          </label>
          <label>
            Yorum (isteğe bağlı)
            <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Sonucu kaydet
          </button>
        </form>
      )}

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      <h2>Sonuçlar</h2>
      {labs === null && !error && <p>Yükleniyor…</p>}
      {labs && labs.length === 0 && <p className="muted">Henüz laboratuvar sonucu yok.</p>}
      {labs && labs.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Test</th>
                <th>Sonuç</th>
                <th>Referans</th>
                <th>Numune tarihi</th>
                <th>Kaynak</th>
                <th>Yorum</th>
                <th>Giren</th>
              </tr>
            </thead>
            <tbody>
              {labs.map((l) => (
                <tr key={l.lab_id}>
                  <td>{l.test_name}</td>
                  <td>
                    {l.result_value} {l.unit}
                  </td>
                  <td>{refText(l.ref_range_low, l.ref_range_high)}</td>
                  <td>{fmtDate(l.collected_at)}</td>
                  <td>{l.source}</td>
                  <td>{l.doctor_comment ?? '—'}</td>
                  <td>{l.entered_by_name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p className="disclaimer">Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.</p>
    </section>
  )
}
