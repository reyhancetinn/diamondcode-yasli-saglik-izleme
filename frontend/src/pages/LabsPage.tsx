import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { matchesPatientLink } from './patientLink'
import { ApiError, apiGet, apiPatch, apiPost, type AccessiblePatient, type LabResult } from '../api/client'
import './LabsPage.css'
import { useAuth } from '../auth/AuthContext'

// DC-10: Laboratuvar sonuçları (FR-38, FR-39).
// - Giriş: hasta kendi sonucunu, atanmış doktor hastasının sonucunu girer (BR-26). Bakıcı giremez.
// - Test adı desteklenen listeden seçilir (FR-38).
// - Karşılaştırma: seçilen testin son 5 sonucu tarih sırasıyla ve birimiyle, önceki sonuca göre
//   farkla birlikte gösterilir (FR-39). Doktor yorum ekler/günceller. Sistem tanı çıkarmaz.
// - Liste hasta, atanmış doktor ve laboratuvar görme izinli bakıcı tarafından görülür.

type SupportedTest = { test_name: string; unit: string }

function fmtDate(iso: string) {
  return new Date(iso + 'T00:00:00').toLocaleDateString('tr-TR')
}

function num(v: number) {
  return v.toLocaleString('tr-TR', { maximumFractionDigits: 3 })
}

function refText(lo: number | null, hi: number | null) {
  if (lo == null && hi == null) return '—'
  return `${lo != null ? num(lo) : '…'} – ${hi != null ? num(hi) : '…'}`
}

/** İ-6: sonuç referans aralığının dışında mı? Renk tek başına yeterli değil; yazı da gösterilir. */
function outOfRange(l: LabResult): 'high' | 'low' | null {
  if (l.ref_range_high !== null && l.result_value > l.ref_range_high) return 'high'
  if (l.ref_range_low !== null && l.result_value < l.ref_range_low) return 'low'
  return null
}

function ResultCell({ l }: { l: LabResult }) {
  const out = outOfRange(l)
  return (
    <td className={out ? 'lab-out' : undefined}>
      {num(l.result_value)} {l.unit}
      {out && <strong className="lab-flag"> {out === 'high' ? '↑ Yüksek' : '↓ Düşük'}</strong>}
    </td>
  )
}

type RefSuggestion = { ref_range_low: number | null; ref_range_high: number | null; basis: 'previous' | 'general' | 'none'; note: string }

function signed(v: number) {
  const s = v > 0 ? '+' : v < 0 ? '−' : ''
  return `${s}${num(Math.abs(Math.round(v * 1000) / 1000))}`
}

// Son 5 sonucun küçük çizgi grafiği (kütüphanesiz SVG)
function LabTrend({ rows }: { rows: LabResult[] }) {
  const W = 640
  const H = 220
  const P = { l: 64, r: 24, t: 24, b: 40 }
  if (rows.length < 2) return null
  const vals = rows.map((r) => r.result_value)
  let min = Math.min(...vals)
  let max = Math.max(...vals)
  if (min === max) {
    min -= 1
    max += 1
  }
  const x = (i: number) => P.l + (i / (rows.length - 1)) * (W - P.l - P.r)
  const y = (v: number) => P.t + (1 - (v - min) / (max - min)) * (H - P.t - P.b)
  const label = `${rows[0].test_name}: son ${rows.length} sonuç, ${num(vals[0])} ile ${num(vals[vals.length - 1])} ${rows[0].unit} arası`
  return (
    <div className="chart-scroll">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label={label}>
        <title>{label}</title>
        {[min, (min + max) / 2, max].map((v) => (
          <g key={v}>
            <line x1={P.l} x2={W - P.r} y1={y(v)} y2={y(v)} stroke="#d0d9e0" />
            <text x={P.l - 8} y={y(v) + 5} textAnchor="end" fontSize="15" fill="#222">
              {num(Math.round(v * 10) / 10)}
            </text>
          </g>
        ))}
        <polyline fill="none" stroke="#0b3d5c" strokeWidth="3" points={rows.map((r, i) => `${x(i)},${y(r.result_value)}`).join(' ')} />
        {rows.map((r, i) => (
          <g key={r.lab_id}>
            <circle cx={x(i)} cy={y(r.result_value)} r="6" fill="#0b3d5c" stroke="#fff" strokeWidth="2" />
            <text x={x(i)} y={H - 12} textAnchor={i === 0 ? 'start' : i === rows.length - 1 ? 'end' : 'middle'} fontSize="14" fill="#222">
              {fmtDate(r.collected_at)}
            </text>
          </g>
        ))}
      </svg>
    </div>
  )
}

// Proje 3 (D1): hasta dosyasında sekme olarak açılırken `patientId` verilir;
// o zaman başlık ve hasta seçimi gizlenir, yalnızca o hasta gösterilir.
export default function LabsPage({ patientId: fixedPatientId }: { patientId?: number } = {}) {
  const { user } = useAuth()
  const [patients, setPatients] = useState<AccessiblePatient[] | null>(null)
  const [patientId, setPatientId] = useState<number | null>(null)
  const [labs, setLabs] = useState<LabResult[] | null>(null)
  const [tests, setTests] = useState<SupportedTest[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [compareTest, setCompareTest] = useState('')

  const isDoctor = user?.role === 'DOKTOR'
  // Hasta kendine, atanmış doktor hastasına girer (listedeki hastalar zaten atandığı hastalar).
  const canEnter = user?.role === 'HASTA' || isDoctor

  // form
  const [testName, setTestName] = useState('')
  const [value, setValue] = useState('')
  const [unit, setUnit] = useState('')
  const [collectedAt, setCollectedAt] = useState('')
  const [source, setSource] = useState('')
  const [refLow, setRefLow] = useState('')
  const [refHigh, setRefHigh] = useState('')
  const [comment, setComment] = useState('')
  const [refHint, setRefHint] = useState<string | null>(null)
  const [refTouched, setRefTouched] = useState(false)

  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((all) => {
        const list = all.filter((p) => p.can_view_labs)
        setPatients(list)
        // Doktor panelinden gelindiyse (?hasta=ID) o hasta seçili açılır (G2).
        const wanted = fixedPatientId ?? Number(new URLSearchParams(window.location.search).get('hasta'))
        const preselect = list.find((p) => p.patient_id === wanted) ?? list[0]
        const valid = preselect && matchesPatientLink(window.location.search, preselect.patient_id)
        setPatientId(valid ? preselect.patient_id : null)
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta listesi yüklenemedi.'))
    apiGet<SupportedTest[]>('/labs/tests')
      .then(setTests)
      .catch(() => setTests([]))
  }, [fixedPatientId])

  const loadLabs = useCallback(() => {
    if (patientId == null) return
    setError(null)
    apiGet<LabResult[]>(`/patients/${patientId}/labs`)
      .then(setLabs)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Sonuçlar yüklenemedi.'))
  }, [patientId])

  useEffect(loadLabs, [loadLabs])

  // Sonucu olan testler (karşılaştırma seçimi için)
  const testsWithResults = useMemo(() => [...new Set((labs ?? []).map((l) => l.test_name))].sort((a, b) => a.localeCompare(b, 'tr')), [labs])
  const selectedCompare = testsWithResults.includes(compareTest) ? compareTest : (testsWithResults[0] ?? '')
  // FR-39: aynı testin son 5 sonucu, eskiden yeniye
  const lastFive = useMemo(
    () =>
      (labs ?? [])
        .filter((l) => l.test_name === selectedCompare)
        .sort((a, b) => a.collected_at.localeCompare(b.collected_at) || a.lab_id - b.lab_id)
        .slice(-5),
    [labs, selectedCompare],
  )

  function onTestChange(name: string) {
    setTestName(name)
    const t = tests.find((x) => x.test_name === name)
    setUnit(t ? t.unit : '')
    setRefHint(null)
    if (!name || !patientId) return
    // İ-6: önerilen referans aralığı (önce önceki sonuç, yoksa kaynaklı genel aralık).
    // Kullanıcı aralığı kendisi yazdıysa üzerine yazılmaz.
    apiGet<RefSuggestion>(`/patients/${patientId}/labs/reference?test_name=${encodeURIComponent(name)}`)
      .then((r) => {
        if (!refTouched) {
          setRefLow(r.ref_range_low !== null ? String(r.ref_range_low) : '')
          setRefHigh(r.ref_range_high !== null ? String(r.ref_range_high) : '')
        }
        setRefHint(r.note)
      })
      .catch(() => setRefHint(null))
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (patientId == null) return
    setError(null)
    setNotice(null)
    const body: Record<string, unknown> = {
      test_name: testName,
      result_value: Number(value),
      unit: unit.trim(),
      collected_at: collectedAt,
      source: source.trim(),
    }
    if (refLow.trim()) body.ref_range_low = Number(refLow)
    if (refHigh.trim()) body.ref_range_high = Number(refHigh)
    if (isDoctor && comment.trim()) body.doctor_comment = comment.trim()

    setBusy(true)
    try {
      await apiPost<LabResult>(`/patients/${patientId}/labs`, body)
      setNotice('Laboratuvar sonucu kaydedildi.')
      setCompareTest(testName)
      setTestName('')
      setValue('')
      setUnit('')
      setRefLow('')
      setRefHigh('')
      setRefHint(null)
      setRefTouched(false)
      setComment('')
      loadLabs()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sonuç kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function editComment(l: LabResult) {
    const text = window.prompt('Doktor yorumu:', l.doctor_comment ?? '')
    if (text == null) return
    if (!text.trim()) {
      setError('Yorum boş olamaz.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await apiPatch<LabResult>(`/labs/${l.lab_id}/comment`, { doctor_comment: text.trim() })
      setNotice('Yorum kaydedildi.')
      loadLabs()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Yorum kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  if (patients === null && !error) return <p>Yükleniyor…</p>
  if (patients === null) return <p className="alert alert-error" role="alert">{error}</p>
  if (patientId === null && new URLSearchParams(window.location.search).has('hasta')) {
    return (
      <p className="alert alert-error" role="alert">
        Bu hastaya erişilemiyor. Panelinizden geçerli bir hasta seçin.
      </p>
    )
  }
  if (patients && patients.length === 0)
    return (
      <section>
        <h1>Laboratuvar sonuçları</h1>
        <p className="alert alert-ok">Görüntüleyebileceğiniz bir hasta yok.</p>
      </section>
    )

  return (
    <section>
      {!fixedPatientId && <h1>Laboratuvar sonuçları</h1>}

      {!fixedPatientId && patients && patients.length > 1 && (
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
            <select value={testName} onChange={(e) => onTestChange(e.target.value)} required>
              <option value="">Test seçin</option>
              {tests.map((t) => (
                <option key={t.test_name} value={t.test_name}>
                  {t.test_name}
                </option>
              ))}
            </select>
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
              Referans alt (isteğe bağlı)
              <input type="number" step="any" value={refLow} onChange={(e) => { setRefLow(e.target.value); setRefTouched(true) }} />
            </label>
            <label>
              Referans üst (isteğe bağlı)
              <input type="number" step="any" value={refHigh} onChange={(e) => { setRefHigh(e.target.value); setRefTouched(true) }} />
            </label>
          </div>
          {refHint && <p className="hint" role="status">{refHint}</p>}
          <label>
            Numune tarihi
            <input
              type="date"
              value={collectedAt}
              max={new Date().toISOString().slice(0, 10)}
              onChange={(e) => setCollectedAt(e.target.value)}
              required
            />
          </label>
          <label>
            Kaynak (laboratuvar)
            <input value={source} onChange={(e) => setSource(e.target.value)} maxLength={120} required />
          </label>
          {isDoctor && (
            <label>
              Doktor yorumu (isteğe bağlı)
              <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} />
            </label>
          )}
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Sonucu kaydet
          </button>
        </form>
      )}

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      {labs && testsWithResults.length > 0 && (
        <>
          <h2>Karşılaştırma</h2>
          <label className="inline-label">
            Test{' '}
            <select value={selectedCompare} onChange={(e) => setCompareTest(e.target.value)}>
              {testsWithResults.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <p className="hint">Son {lastFive.length} sonuç, eskiden yeniye. Sistem sonuçlardan tanı çıkarmaz.</p>
          <LabTrend rows={lastFive} />
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Numune tarihi</th>
                  <th>Sonuç</th>
                  <th>Önceki sonuca göre</th>
                  <th>Referans</th>
                  <th>Doktor yorumu</th>
                  {isDoctor && <th>İşlem</th>}
                </tr>
              </thead>
              <tbody>
                {lastFive.map((l, i) => {
                  const prev = i > 0 ? lastFive[i - 1] : null
                  return (
                    <tr key={l.lab_id}>
                      <td>{fmtDate(l.collected_at)}</td>
                      <ResultCell l={l} />
                      <td>{prev && prev.unit === l.unit ? `${signed(l.result_value - prev.result_value)} ${l.unit}` : '—'}</td>
                      <td>{refText(l.ref_range_low, l.ref_range_high)}</td>
                      <td>{l.doctor_comment ?? '—'}</td>
                      {isDoctor && (
                        <td className="actions">
                          <button type="button" className="btn btn-light btn-small" disabled={busy} onClick={() => editComment(l)}>
                            {l.doctor_comment ? 'Yorumu düzenle' : 'Yorum ekle'}
                          </button>
                        </td>
                      )}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      <h2>Tüm sonuçlar</h2>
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
                  <ResultCell l={l} />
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
