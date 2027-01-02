import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ALERTS_CHANGED_EVENT, ApiError, apiPost, type AlertBrief, type ReadingCreated, type ReadingType } from '../api/client'
import { SEVERITY_LABEL } from '../api/alertLabels'
import { READING_LABELS } from '../api/readingTypes'
import './QuickReadingEntry.css'

/**
 * Proje 3 · İ-5: Hasta panelinden tek adımda ölçüm girişi.
 * - Tarih/saat "şimdi", birim varsayılan birim (backend measured_at boşsa şimdiyi yazar).
 * - Tansiyon aletinin gösterdiği nabız aynı formdan girilir (ayrı bir nabız ölçümü olarak kaydedilir).
 * - Kayıttan sonra sonuç açıkça söylenir: uyarı oluşmadıysa "uyarı oluşmadı", oluştuysa
 *   uyarının önemi ve backend'in ürettiği mesaj (doktor bilgilendirildiyse mesaj bunu içerir).
 *   "Normal" denmez: her ölçüm türü için tanımlı bir sınır olmayabilir.
 */

const UNIT: Record<ReadingType, string> = {
  GLUCOSE: 'mg/dL', BP: 'mmHg', HEART_RATE: 'bpm', SPO2: '%', TEMPERATURE: '°C', WEIGHT: 'kg',
}

type Result = {
  saved: string[]          // "Kan şekeri 126 mg/dL" gibi kaydedilenler
  alerts: AlertBrief[]
  bmi: number | null
  partialError: string | null  // tansiyon kaydedildi ama nabız kaydedilemedi
}

const SEVERITY_ORDER: Record<AlertBrief['severity'], number> = { URGENT: 0, WARNING: 1, INFO: 2 }

/** Türkçe klavyede "36,5" yazılır; backend sayı ister. Boşsa null. */
function parseNumber(text: string): number | null {
  const t = text.trim().replace(',', '.')
  if (!t) return null
  const n = Number(t)
  return Number.isFinite(n) ? n : null
}

const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toLocaleString('tr-TR', { maximumFractionDigits: 1 }))

export default function QuickReadingEntry({
  patientId, type, onSaved,
}: { patientId: number; type: ReadingType; onSaved: (alertsChanged: boolean) => void }) {
  const [primary, setPrimary] = useState('')
  const [secondary, setSecondary] = useState('')
  const [pulse, setPulse] = useState('')
  const [tag, setTag] = useState<'' | 'aclik' | 'tokluk'>('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [shownType, setShownType] = useState(type)

  // Kullanıcı başka bir türe geçince eski giriş ve sonuç temizlenir.
  if (shownType !== type) {
    setShownType(type)
    setPrimary(''); setSecondary(''); setPulse(''); setTag('')
    setError(null); setResult(null)
  }

  const isBp = type === 'BP'
  const label = READING_LABELS[type]
  const unit = UNIT[type]

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setResult(null)

    const p = parseNumber(primary)
    const s = isBp ? parseNumber(secondary) : null
    const hr = isBp ? parseNumber(pulse) : null
    if (p === null) return setError(isBp ? 'Büyük tansiyonu yazın.' : `${label} değerini yazın.`)
    if (isBp && s === null) return setError('Küçük tansiyonu yazın.')
    if (isBp && s !== null && p <= s) return setError('Büyük tansiyon, küçük tansiyondan yüksek olmalı.')
    if (isBp && pulse.trim() && hr === null) return setError('Nabız bir sayı olmalı.')

    const body: Record<string, unknown> = { reading_type: type, unit, value_primary: p }
    if (isBp) body.value_secondary = s
    if (type === 'GLUCOSE' && tag) body.context_tag = tag

    setBusy(true)
    try {
      const res = await apiPost<ReadingCreated>(`/patients/${patientId}/readings`, body)
      const next: Result = {
        saved: [isBp ? `Tansiyon ${fmt(p)} / ${fmt(s as number)} mmHg` : `${label} ${fmt(p)} ${unit}`],
        alerts: [...res.triggered_alerts],
        bmi: res.bmi,
        partialError: null,
      }
      if (isBp && hr !== null) {
        try {
          const r2 = await apiPost<ReadingCreated>(`/patients/${patientId}/readings`,
            { reading_type: 'HEART_RATE', unit: 'bpm', value_primary: hr })
          next.saved.push(`Nabız ${fmt(hr)} bpm`)
          next.alerts.push(...r2.triggered_alerts)
        } catch (err) {
          next.partialError = 'Tansiyon kaydedildi ama nabız kaydedilemedi: '
            + (err instanceof ApiError ? err.message : 'bilinmeyen hata')
        }
      }
      next.alerts.sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity])
      setResult(next)
      setPrimary(''); setSecondary(''); setPulse(''); setTag('')
      const alertsChanged = next.alerts.length > 0
      // Menü rozeti (AlertBadge) ve Uyarılar sayfası bu olayı dinler; panel de açık uyarıları yeniler.
      if (alertsChanged) window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT))
      onSaved(alertsChanged)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Ölçüm kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card quick-entry" aria-labelledby="qe-title">
      <h2 id="qe-title">{label} gir</h2>
      <p className="hint">Tarih ve saat otomatik olarak "şimdi" kaydedilir. Başka bir ölçüm için yukarıdaki kartlardan birine dokunun.</p>

      <form onSubmit={submit} noValidate>
        {isBp ? (
          <div className="qe-row">
            <label>Büyük tansiyon (mmHg)
              <input inputMode="decimal" autoComplete="off" value={primary}
                onChange={(e) => setPrimary(e.target.value)} placeholder="ör. 130" />
            </label>
            <label>Küçük tansiyon (mmHg)
              <input inputMode="decimal" autoComplete="off" value={secondary}
                onChange={(e) => setSecondary(e.target.value)} placeholder="ör. 85" />
            </label>
            <label>Nabız (bpm) <span className="muted">· isteğe bağlı</span>
              <input inputMode="decimal" autoComplete="off" value={pulse}
                onChange={(e) => setPulse(e.target.value)} placeholder="ör. 72" />
            </label>
          </div>
        ) : (
          <label>{label} ({unit})
            <input inputMode="decimal" autoComplete="off" value={primary}
              onChange={(e) => setPrimary(e.target.value)}
              placeholder={type === 'TEMPERATURE' ? 'ör. 36,5' : 'ör. ' + ({ GLUCOSE: 110, HEART_RATE: 72, SPO2: 97, WEIGHT: 70 } as Record<string, number>)[type]} />
          </label>
        )}
        {isBp && <p className="hint">Tansiyon aletiniz nabzı da gösteriyorsa aynı anda girebilirsiniz.</p>}

        {type === 'GLUCOSE' && (
          <fieldset className="qe-tags">
            <legend>Ne zaman ölçtünüz? <span className="muted">· isteğe bağlı</span></legend>
            {([['aclik', 'Aç karnına'], ['tokluk', 'Yemekten sonra']] as const).map(([v, t]) => (
              <button key={v} type="button" className={`btn ${tag === v ? 'btn-primary' : 'btn-light'}`}
                aria-pressed={tag === v} onClick={() => setTag(tag === v ? '' : v)}>{t}</button>
            ))}
          </fieldset>
        )}

        <div className="card-actions">
          <button type="submit" className="btn btn-primary btn-big" disabled={busy}>
            {busy ? 'Kaydediliyor…' : 'Kaydet'}
          </button>
          <Link className="btn btn-light btn-big" to="/olcumler">Geçmiş ve ayrıntılı giriş</Link>
        </div>
      </form>

      <div aria-live="polite">
        {error && <p className="alert alert-error" role="alert">{error}</p>}
        {result && <ResultBox result={result} />}
      </div>
    </section>
  )
}

function ResultBox({ result }: { result: Result }) {
  const urgent = result.alerts.some((a) => a.severity === 'URGENT')
  return (
    <>
      {result.alerts.length === 0 ? (
        <div className="alert alert-ok qe-result">
          <p className="qe-big">✓ Kaydedildi</p>
          <p>{result.saved.join(' · ')}</p>
          <p>Bu ölçüm için uyarı oluşmadı.</p>
          {result.bmi != null && <p>Vücut kitle indeksi: {fmt(result.bmi)} kg/m²</p>}
        </div>
      ) : (
        <div className={`alert ${urgent ? 'alert-error' : 'alert-warn'} qe-result`} role="alert">
          <p className="qe-big">{urgent ? '⚠ Acil değer' : '⚠ Sınırın dışında'}</p>
          <p>Kaydedildi: {result.saved.join(' · ')}</p>
          <ul className="qe-alerts">
            {result.alerts.map((a) => (
              <li key={a.alert_id}><strong>{SEVERITY_LABEL[a.severity]}:</strong> {a.message}</li>
            ))}
          </ul>
          {urgent && <p className="qe-big">Kendinizi kötü hissediyorsanız hemen 112'yi arayın.</p>}
          <p><Link to="/uyarilar">Uyarılarımı aç</Link></p>
        </div>
      )}
      {result.partialError && <p className="alert alert-error" role="alert">{result.partialError}</p>}
    </>
  )
}
