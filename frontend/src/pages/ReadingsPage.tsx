import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { matchesPatientLink } from './patientLink'
import {
  ApiError, apiGet, apiPost,
  type AccessiblePatient, type Reading, type ReadingCreated, type ReadingType,
} from '../api/client'
import ReadingsChart from '../components/ReadingsChart'

// DC-09: Ölçüm ekleme / listeleme / iptal ekranı (FR-13–FR-23, FR-45).
// - Ölçümü hasta ve ölçüm girme izinli bakıcı girer; doktor girmez (BR-26).
// - Form, liste ve iptal düğmesi kullanıcının o hastadaki iznine göre görünür (FR-42).
// - Geçmiş: 7/30/90 gün veya özel aralık; seçilen tür için grafik ve tablo (FR-45).
//   Tabloda önceki geçerli ölçüme göre fark, yüzde değişim ve saatlik hız (FR-22/23),
//   kiloda BMI (FR-21) bulunur. Bu değerler sunucuda hesaplanır, saklanmaz.

type Meta = { label: string; units: string[]; bp: boolean; tag?: boolean; unit: string }

const TYPE_META: Record<ReadingType, Meta> = {
  GLUCOSE: { label: 'Kan şekeri', units: ['mg/dL', 'mmol/L'], bp: false, tag: true, unit: 'mg/dL' },
  BP: { label: 'Tansiyon', units: ['mmHg'], bp: true, unit: 'mmHg' },
  HEART_RATE: { label: 'Nabız', units: ['bpm'], bp: false, unit: 'bpm' },
  SPO2: { label: 'SpO₂', units: ['%'], bp: false, unit: '%' },
  TEMPERATURE: { label: 'Vücut ısısı', units: ['°C'], bp: false, unit: '°C' },
  WEIGHT: { label: 'Kilo', units: ['kg'], bp: false, unit: 'kg' },
}
const TYPE_ORDER = Object.keys(TYPE_META) as ReadingType[]

const DAY_MS = 24 * 60 * 60 * 1000
const CONFIRM_AGE_DAYS = 7 // BR-06
const MAX_AGE_DAYS = 30 // BR-06

type Period = 7 | 30 | 90 | 'custom'

function fmtLocal(utcIso: string) {
  return new Date(utcIso + 'Z').toLocaleString('tr-TR')
}

function num(v: number, digits = 1) {
  return v.toLocaleString('tr-TR', { maximumFractionDigits: digits })
}

function signed(v: number | null, digits = 1, suffix = '') {
  if (v == null) return '—'
  const s = v > 0 ? '+' : v < 0 ? '−' : ''
  return `${s}${num(Math.abs(v), digits)}${suffix}`
}

// datetime-local için yerel saat biçimi (YYYY-AA-GGTSS:DD)
function toLocalInput(d: Date) {
  const off = d.getTimezoneOffset() * 60000
  return new Date(d.getTime() - off).toISOString().slice(0, 16)
}

function todayStr(offsetDays = 0) {
  return toLocalInput(new Date(Date.now() + offsetDays * DAY_MS)).slice(0, 10)
}

// Proje 3 (D1): hasta dosyasında sekme olarak açılırken `patientId` verilir;
// o zaman başlık ve hasta seçimi gizlenir, yalnızca o hasta gösterilir.
export default function ReadingsPage({ patientId: fixedPatientId }: { patientId?: number } = {}) {
  const [patients, setPatients] = useState<AccessiblePatient[] | null>(null)
  const [patientId, setPatientId] = useState<number | null>(null)
  const [readings, setReadings] = useState<Reading[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [alerts, setAlerts] = useState<ReadingCreated['triggered_alerts']>([])
  const [busy, setBusy] = useState(false)

  // form alanları
  const [type, setType] = useState<ReadingType>('GLUCOSE')
  const [unit, setUnit] = useState<string>('mg/dL')
  const [primary, setPrimary] = useState('')
  const [secondary, setSecondary] = useState('')
  const [tag, setTag] = useState('')
  const [measuredAt, setMeasuredAt] = useState('')
  const [confirmOld, setConfirmOld] = useState(false)

  // geçmiş filtreleri (FR-45)
  const [period, setPeriod] = useState<Period>(7)
  const [from, setFrom] = useState(todayStr(-30))
  const [to, setTo] = useState(todayStr())
  const [viewType, setViewType] = useState<ReadingType>('GLUCOSE')

  const meta = TYPE_META[type]

  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((list) => {
        setPatients(list)
        // Doktor panelinden gelindiyse (?hasta=ID) o hasta seçili açılır (G2).
        const wanted = fixedPatientId ?? Number(new URLSearchParams(window.location.search).get('hasta'))
        const preselect = list.find((p) => p.patient_id === wanted) ?? list[0]
        const valid = preselect && matchesPatientLink(window.location.search, preselect.patient_id)
        setPatientId(valid ? preselect.patient_id : null)
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta listesi yüklenemedi.'))
  }, [fixedPatientId])

  const selectedPatient = useMemo(
    () => patients?.find((p) => p.patient_id === patientId) ?? null,
    [patients, patientId],
  )
  const canView = selectedPatient?.can_view_readings ?? false
  const canEnter = selectedPatient?.can_enter_readings ?? false
  const canVoid = selectedPatient?.can_void ?? false

  const query = (period === 'custom' ? `from=${from}&to=${to}` : `days=${period}`) + `&reading_type=${viewType}`

  const loadReadings = useCallback(() => {
    if (patientId == null || !canView) {
      setReadings(null)
      return
    }
    if (period === 'custom' && (!from || !to || from > to)) {
      setError('Özel aralıkta başlangıç tarihi bitiş tarihinden önce olmalıdır.')
      return
    }
    setError(null)
    apiGet<Reading[]>(`/patients/${patientId}/readings?${query}`)
      .then(setReadings)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Ölçümler yüklenemedi.'))
  }, [patientId, canView, query, period, from, to])

  useEffect(loadReadings, [loadReadings])

  // Tür değişince birimi o türün ilk birimine çek.
  function onTypeChange(next: ReadingType) {
    setType(next)
    setUnit(TYPE_META[next].units[0])
    setSecondary('')
    setTag('')
  }

  const ageDays = measuredAt ? (Date.now() - new Date(measuredAt).getTime()) / DAY_MS : 0
  const needsConfirm = ageDays > CONFIRM_AGE_DAYS

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (patientId == null) return
    setError(null)
    setNotice(null)
    setAlerts([])

    if (ageDays > MAX_AGE_DAYS) {
      setError(`${MAX_AGE_DAYS} günden eski ölçüm elle girilemez.`)
      return
    }
    if (needsConfirm && !confirmOld) {
      setError(`Ölçüm zamanı ${CONFIRM_AGE_DAYS} günden eski. Tarih doğruysa onay kutusunu işaretleyin.`)
      return
    }

    const body: Record<string, unknown> = { reading_type: type, unit, value_primary: Number(primary) }
    if (meta.bp) body.value_secondary = Number(secondary)
    if (meta.tag && tag.trim()) body.context_tag = tag.trim()
    if (measuredAt) body.measured_at = new Date(measuredAt).toISOString()
    if (needsConfirm) body.confirm_old_date = true

    setBusy(true)
    try {
      const res = await apiPost<ReadingCreated>(`/patients/${patientId}/readings`, body)
      setNotice(res.bmi != null ? `Ölçüm kaydedildi. Vücut kitle indeksi (BMI): ${num(res.bmi)} kg/m².` : 'Ölçüm kaydedildi.')
      setAlerts(res.triggered_alerts)
      setPrimary('')
      setSecondary('')
      setTag('')
      setMeasuredAt('')
      setConfirmOld(false)
      setViewType(type)
      loadReadings()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Ölçüm kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function voidReading(r: Reading) {
    const reason = window.prompt('İptal gerekçesi (zorunlu):')
    if (reason == null) return
    if (!reason.trim()) {
      setError('İptal için gerekçe zorunludur.')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const res = await apiPost<{ closed_alerts?: number }>(`/readings/${r.reading_id}/void`, { reason: reason.trim() })
      // CR-12: ölçümün oluşturduğu uyarı kapandıysa kullanıcıya söylenir
      setNotice(res.closed_alerts
        ? 'Ölçüm iptal edildi. Bu ölçümün oluşturduğu uyarı da kapatıldı.'
        : 'Ölçüm iptal edildi.')
      loadReadings()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İptal yapılamadı.')
    } finally {
      setBusy(false)
    }
  }

  // Backend yalnızca seçilen türü döner; tür değişirken eski liste kısa süre görünmesin diye yine süzülür.
  const shown = useMemo(() => (readings ?? []).filter((r) => r.reading_type === viewType), [readings, viewType])
  const viewMeta = TYPE_META[viewType]
  const range =
    period === 'custom' && from && to
      ? { start: new Date(from + 'T00:00:00').getTime(), end: new Date(to + 'T23:59:59').getTime() }
      : undefined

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
        <h1>Ölçümler</h1>
        <p className="alert alert-ok">Görüntüleyebileceğiniz bir hasta yok.</p>
      </section>
    )

  return (
    <section>
      {!fixedPatientId && <h1>Ölçümler</h1>}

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
      {selectedPatient && patients && patients.length === 1 && (
        <p className="muted">Hasta: {selectedPatient.full_name}</p>
      )}

      {/* Ölçüm formu: yalnızca ölçüm girme yetkisi olana (hasta, izinli bakıcı) */}
      {canEnter && (
        <form className="form-card" onSubmit={submit}>
          <h2>Yeni ölçüm</h2>
          <label>
            Tür
            <select value={type} onChange={(e) => onTypeChange(e.target.value as ReadingType)}>
              {TYPE_ORDER.map((t) => (
                <option key={t} value={t}>
                  {TYPE_META[t].label}
                </option>
              ))}
            </select>
          </label>

          {meta.bp ? (
            <div className="radio-group">
              <label>
                Büyük tansiyon (sistolik)
                <input type="number" step="any" value={primary} onChange={(e) => setPrimary(e.target.value)} required />
              </label>
              <label>
                Küçük tansiyon (diyastolik)
                <input type="number" step="any" value={secondary} onChange={(e) => setSecondary(e.target.value)} required />
              </label>
            </div>
          ) : (
            <label>
              Değer
              <input type="number" step="any" value={primary} onChange={(e) => setPrimary(e.target.value)} required />
            </label>
          )}

          <label>
            Birim
            <select value={unit} onChange={(e) => setUnit(e.target.value)} disabled={meta.units.length === 1}>
              {meta.units.map((u) => (
                <option key={u} value={u}>
                  {u}
                </option>
              ))}
            </select>
          </label>

          {meta.tag && (
            <label>
              Açlık/tokluk (isteğe bağlı)
              <select value={tag} onChange={(e) => setTag(e.target.value)}>
                <option value="">—</option>
                <option value="aclik">Açlık</option>
                <option value="tokluk">Tokluk</option>
              </select>
            </label>
          )}

          <label>
            Ölçüm zamanı (boşsa şimdi)
            <input
              type="datetime-local"
              value={measuredAt}
              min={toLocalInput(new Date(Date.now() - MAX_AGE_DAYS * DAY_MS))}
              max={toLocalInput(new Date())}
              onChange={(e) => {
                setMeasuredAt(e.target.value)
                setConfirmOld(false)
              }}
            />
          </label>
          <p className="hint">En fazla {MAX_AGE_DAYS} gün öncesine ait ölçüm girilebilir.</p>

          {needsConfirm && (
            <label className="checkbox">
              <input type="checkbox" checked={confirmOld} onChange={(e) => setConfirmOld(e.target.checked)} />
              Bu ölçüm {CONFIRM_AGE_DAYS} günden eski. Tarihin doğru olduğunu onaylıyorum.
            </label>
          )}

          <button type="submit" className="btn btn-primary" disabled={busy}>
            Ölçümü kaydet
          </button>
        </form>
      )}

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      {alerts.length > 0 && (
        <div className="alert alert-error" role="alert">
          <strong>Uyarı üretildi:</strong>
          <ul>
            {alerts.map((a) => (
              <li key={a.alert_id}>
                [{a.severity}] {a.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Ölçüm geçmişi: yalnızca görme yetkisi olana */}
      {selectedPatient && !canView && (
        <p className="alert alert-ok">
          Bu hasta için yalnızca ölçüm girme izniniz var. Geçmiş ölçümleri görmek için hastanın izin vermesi gerekir.
        </p>
      )}

      {canView && (
        <>
          <h2>Ölçüm geçmişi</h2>
          <div className="history-filters">
            <label>
              Ölçüm türü
              <select value={viewType} onChange={(e) => setViewType(e.target.value as ReadingType)}>
                {TYPE_ORDER.map((t) => (
                  <option key={t} value={t}>
                    {TYPE_META[t].label}
                  </option>
                ))}
              </select>
            </label>
            <fieldset className="period-group">
              <legend>Dönem</legend>
              {([7, 30, 90] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  className={`btn btn-small ${period === d ? 'btn-primary' : 'btn-light'}`}
                  aria-pressed={period === d}
                  onClick={() => setPeriod(d)}
                >
                  {d} gün
                </button>
              ))}
              <button
                type="button"
                className={`btn btn-small ${period === 'custom' ? 'btn-primary' : 'btn-light'}`}
                aria-pressed={period === 'custom'}
                onClick={() => setPeriod('custom')}
              >
                Özel aralık
              </button>
            </fieldset>
            {period === 'custom' && (
              <div className="radio-group">
                <label>
                  Başlangıç
                  <input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
                </label>
                <label>
                  Bitiş
                  <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
                </label>
              </div>
            )}
          </div>

          {readings === null && !error && <p>Yükleniyor…</p>}
          {readings && (
            <ReadingsChart
              readings={shown}
              days={typeof period === 'number' ? period : 7}
              range={range}
              unit={viewMeta.unit}
              isBp={viewMeta.bp}
              label={viewMeta.label}
            />
          )}

          {readings && shown.length > 0 && (
            <div className="table-wrap">
              <table className="data-table">
                <caption className="sr-only">
                  {viewMeta.label} ölçümleri; önceki geçerli ölçüme göre fark, yüzde değişim ve saatlik hız
                </caption>
                <thead>
                  <tr>
                    <th>Ölçüm zamanı</th>
                    <th>Değer</th>
                    {viewType === 'WEIGHT' && <th>BMI (kg/m²)</th>}
                    <th>Fark</th>
                    <th>Değişim</th>
                    <th>Hız (saat başına)</th>
                    <th>Giren</th>
                    <th>Durum</th>
                    {canVoid && <th>İşlem</th>}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => {
                    const value =
                      r.value_secondary != null ? `${num(r.value_primary)}/${num(r.value_secondary)}` : num(r.value_primary)
                    const diff =
                      r.diff_secondary != null ? `${signed(r.diff)} / ${signed(r.diff_secondary)}` : signed(r.diff)
                    return (
                      <tr key={r.reading_id} className={r.status === 'VOIDED' ? 'row-voided' : undefined}>
                        <td>{fmtLocal(r.measured_at)}</td>
                        <td>
                          {value} {r.unit}
                          {r.context_tag ? ` · ${r.context_tag === 'aclik' ? 'açlık' : r.context_tag === 'tokluk' ? 'tokluk' : r.context_tag}` : ''}
                        </td>
                        {viewType === 'WEIGHT' && <td>{r.bmi != null ? num(r.bmi) : '—'}</td>}
                        <td>{diff}</td>
                        <td>{signed(r.diff_pct, 1, ' %')}</td>
                        <td>{r.rate_per_hour != null ? `${signed(r.rate_per_hour, 2)} ${r.unit}/sa` : '—'}</td>
                        <td>{r.entered_by_name}</td>
                        <td>
                          {r.status === 'VOIDED' ? (
                            <span className="badge badge-error" title={r.void_reason ?? ''}>
                              İptal
                            </span>
                          ) : (
                            <span className="badge badge-ok">Geçerli</span>
                          )}
                        </td>
                        {canVoid && (
                          <td className="actions">
                            {r.status === 'ACTIVE' && (
                              <button
                                type="button"
                                className="btn btn-danger btn-small"
                                disabled={busy}
                                onClick={() => voidReading(r)}
                              >
                                İptal et
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {readings && shown.length > 0 && (
            <p className="hint">
              Fark ve değişim, aynı türdeki bir önceki geçerli ölçüme göre hesaplanır. İptal edilen ölçümler hesaba katılmaz.
            </p>
          )}
        </>
      )}

      <p className="disclaimer">Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.</p>
    </section>
  )
}
