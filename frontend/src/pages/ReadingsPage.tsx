import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  ApiError, apiGet, apiPost,
  type AccessiblePatient, type Reading, type ReadingCreated, type ReadingType,
} from '../api/client'
import { useAuth } from '../auth/AuthContext'

// DC-09: Ölçüm ekleme / listeleme / iptal ekranı (FR-13–FR-20).
// Hasta kendi ölçümlerini; atanmış doktor ve izinli bakıcı ilgili hastanınkini görür.

type Meta = { label: string; units: string[]; bp: boolean; tag?: boolean }

const TYPE_META: Record<ReadingType, Meta> = {
  GLUCOSE: { label: 'Kan şekeri', units: ['mg/dL', 'mmol/L'], bp: false, tag: true },
  BP: { label: 'Tansiyon', units: ['mmHg'], bp: true },
  HEART_RATE: { label: 'Nabız', units: ['bpm'], bp: false },
  SPO2: { label: 'SpO₂', units: ['%'], bp: false },
  TEMPERATURE: { label: 'Vücut ısısı', units: ['°C'], bp: false },
  WEIGHT: { label: 'Kilo', units: ['kg'], bp: false },
}
const TYPE_ORDER = Object.keys(TYPE_META) as ReadingType[]

function fmtLocal(utcIso: string) {
  return new Date(utcIso + 'Z').toLocaleString('tr-TR')
}

export default function ReadingsPage() {
  const { user } = useAuth()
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

  const meta = TYPE_META[type]
  const canVoid = user?.role !== 'BAKICI' // bakıcı iptal edemez (backend de engeller)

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

  const loadReadings = useCallback(() => {
    if (patientId == null) return
    setError(null)
    apiGet<Reading[]>(`/patients/${patientId}/readings?days=3650`)
      .then(setReadings)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Ölçümler yüklenemedi.'))
  }, [patientId])

  useEffect(loadReadings, [loadReadings])

  // Tür değişince birimi o türün ilk birimine çek.
  function onTypeChange(next: ReadingType) {
    setType(next)
    setUnit(TYPE_META[next].units[0])
    setSecondary('')
    setTag('')
  }

  const selectedPatient = useMemo(
    () => patients?.find((p) => p.patient_id === patientId) ?? null,
    [patients, patientId],
  )

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (patientId == null) return
    setError(null)
    setNotice(null)
    setAlerts([])

    const body: Record<string, unknown> = { reading_type: type, unit, value_primary: Number(primary) }
    if (meta.bp) body.value_secondary = Number(secondary)
    if (meta.tag && tag.trim()) body.context_tag = tag.trim()
    if (measuredAt) body.measured_at = new Date(measuredAt).toISOString()

    setBusy(true)
    try {
      const res = await apiPost<ReadingCreated>(`/patients/${patientId}/readings`, body)
      setNotice('Ölçüm kaydedildi.')
      setAlerts(res.triggered_alerts)
      setPrimary('')
      setSecondary('')
      setTag('')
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
      await apiPost(`/readings/${r.reading_id}/void`, { reason: reason.trim() })
      setNotice('Ölçüm iptal edildi.')
      loadReadings()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İptal yapılamadı.')
    } finally {
      setBusy(false)
    }
  }

  if (patients === null && !error) return <p>Yükleniyor…</p>
  if (patients && patients.length === 0)
    return (
      <section>
        <h1>Ölçümler</h1>
        <p className="alert alert-ok">Görüntüleyebileceğiniz bir hasta yok.</p>
      </section>
    )

  return (
    <section>
      <h1>Ölçümler</h1>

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
      {selectedPatient && patients && patients.length === 1 && (
        <p className="muted">Hasta: {selectedPatient.full_name}</p>
      )}

      {/* Ölçüm formu */}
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
          <input type="datetime-local" value={measuredAt} onChange={(e) => setMeasuredAt(e.target.value)} />
        </label>

        <button type="submit" className="btn btn-primary" disabled={busy}>
          Ölçümü kaydet
        </button>
      </form>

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

      {/* Ölçüm listesi */}
      <h2>Ölçüm geçmişi</h2>
      {readings === null && !error && <p>Yükleniyor…</p>}
      {readings && readings.length === 0 && <p className="muted">Henüz ölçüm yok.</p>}
      {readings && readings.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Tür</th>
                <th>Değer</th>
                <th>Ölçüm zamanı</th>
                <th>Giren</th>
                <th>Durum</th>
                {canVoid && <th>İşlem</th>}
              </tr>
            </thead>
            <tbody>
              {readings.map((r) => {
                const value =
                  r.value_secondary != null ? `${r.value_primary}/${r.value_secondary}` : `${r.value_primary}`
                return (
                  <tr key={r.reading_id}>
                    <td>{TYPE_META[r.reading_type]?.label ?? r.reading_type}</td>
                    <td>
                      {value} {r.unit}
                      {r.context_tag ? ` · ${r.context_tag}` : ''}
                    </td>
                    <td>{fmtLocal(r.measured_at)}</td>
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

      <p className="disclaimer">Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.</p>
    </section>
  )
}
