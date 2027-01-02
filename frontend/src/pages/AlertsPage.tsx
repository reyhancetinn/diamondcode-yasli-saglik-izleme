import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ALERTS_CHANGED_EVENT,
  ApiError,
  apiGet,
  apiPost,
  type AlertDetail,
  type ResolutionAction,
} from '../api/client'
import { RESOLUTION_LABEL, SEVERITY_LABEL, alertStateText, formatTime, roleShort } from '../api/alertLabels'
import { READING_LABELS } from '../api/readingTypes'
import { useAuth } from '../auth/AuthContext'

// Uyarı Merkezi (FR-31–FR-34; Proje 3: B3, D3, D5). Aynı ekranı üç rol kullanır:
//  - Hasta ve uyarı izni olan yakın: "Gördüm" düğmesi yok (hoca geri bildirimi: kötü durumdaki
//    hastanın işi düğmeye basmak değil). Ekranda açılan uyarı otomatik "görüldü" kaydedilir.
//    Önem derecesine göre işe yarar adımlar gösterilir: 112'yi ara, yakınını / hastayı ara,
//    tekrar ölç, "Kendimi kötü hissediyorum" (uyarı ACİL olur, doktorda en üste çıkar).
//  - Atanmış doktor: tek akış "Ele al" -> aksiyon seç + not -> "Kapat".
// Hangi butonun görüneceğine backend karar verir (can_report_unwell / can_take / can_resolve);
// aşama atlama ve yetki kontrolleri de backend'de yapılır.
// Liste 30 saniyede bir kendini yeniler (sekme arka plandayken yenilemez).

type Tab = 'action' | 'open' | 'closed'
const POLL_MS = 30_000
// READING_VOIDED'u sistem yazar (ölçüm iptal edilince); doktorun seçenekleri arasında yok.
const ACTIONS = (Object.keys(RESOLUTION_LABEL) as ResolutionAction[]).filter((k) => k !== 'READING_VOIDED')

// Proje 3 (D1): hasta dosyasında sekme olarak `patientId` ile açılır; başlık gizlenir.
export default function AlertsPage({ patientId: fixedPatientId }: { patientId?: number } = {}) {
  const { user } = useAuth()
  const isDoctor = user?.role === 'DOKTOR'
  const [params] = useSearchParams()
  const patientFilter = fixedPatientId ?? (Number(params.get('hasta')) || null)

  const [alerts, setAlerts] = useState<AlertDetail[] | null>(null)
  const [tab, setTab] = useState<Tab>(isDoctor ? 'action' : 'open')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [closingId, setClosingId] = useState<number | null>(null)
  const [action, setAction] = useState<ResolutionAction | null>(null)
  const [note, setNote] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [lastLoad, setLastLoad] = useState<Date | null>(null)

  // background: 30 sn'lik yenileme gibi kullanıcının yapmadığı yüklemeler oturumu uzatmaz (CR-09).
  const load = useCallback((background = false) => {
    const q = new URLSearchParams()
    if (tab === 'closed') q.set('status', 'RESOLVED')
    if (patientFilter) q.set('patient_id', String(patientFilter))
    const query = q.toString()
    apiGet<AlertDetail[]>(`/alerts${query ? `?${query}` : ''}`, { background })
      .then((list) => {
        setAlerts(list)
        setError(null)
        setLastLoad(new Date())
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Uyarılar yüklenemedi.'))
  }, [tab, patientFilter])

  // İlk yükleme + 30 saniyede bir yenileme (D5). Kapatma formu açıkken yazılanı bozmamak için
  // yalnızca liste güncellenir; form durumu ayrı tutulur.
  useEffect(() => {
    load()
    const refresh = () => load(true)
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refresh()
    }, POLL_MS)
    window.addEventListener(ALERTS_CHANGED_EVENT, refresh)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener(ALERTS_CHANGED_EVENT, refresh)
    }
  }, [load])

  // Ekranda açılan uyarılar "görüldü" olarak kaydedilir (hasta ve yakın; düğme yok).
  useEffect(() => {
    if (!alerts || isDoctor || tab === 'closed') return
    const ids = alerts.filter((a) => !a.seen_by_me && a.status !== 'RESOLVED').map((a) => a.alert_id)
    if (ids.length === 0) return
    apiPost<{ recorded: number }>('/alerts/seen', { alert_ids: ids }, { background: true })
      .then(() => {
        setAlerts((list) => (list ?? []).map((a) => (ids.includes(a.alert_id) ? { ...a, seen_by_me: true } : a)))
        window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT))
      })
      .catch(() => {
        /* kaydedilemezse bir sonraki yenilemede tekrar denenir */
      })
  }, [alerts, isDoctor, tab])

  const shown = useMemo(() => {
    if (!alerts) return []
    if (tab === 'action') return alerts.filter((a) => a.can_take || a.can_resolve)
    return alerts
  }, [alerts, tab])

  const patientName = patientFilter ? alerts?.find((a) => a.patient_id === patientFilter)?.patient_name : null

  async function act(alert: AlertDetail, path: 'unwell' | 'take' | 'resolve', body?: unknown) {
    setBusyId(alert.alert_id)
    setError(null)
    setNotice(null)
    try {
      const updated = await apiPost<AlertDetail>(`/alerts/${alert.alert_id}/${path}`, body)
      setAlerts((list) =>
        (list ?? [])
          .map((a) => (a.alert_id === updated.alert_id ? updated : a))
          // Kapatılan uyarı açık listelerden çıkar
          .filter((a) => tab === 'closed' || a.status !== 'RESOLVED'),
      )
      setNotice(
        path === 'unwell'
          ? 'Doktorunuza acil olarak iletildi. Kendinizi çok kötü hissediyorsanız beklemeyin, 112’yi arayın.'
          : path === 'take'
            ? 'Uyarıyı ele aldınız. Yaptığınız işlemi seçip kapatabilirsiniz.'
            : 'Uyarı kapatıldı.',
      )
      if (path === 'take') openClose(updated.alert_id)
      if (path === 'resolve') setClosingId(null)
      window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
      load()
    } finally {
      setBusyId(null)
    }
  }

  function openClose(alertId: number) {
    setClosingId(alertId)
    setAction(null)
    setNote('')
    setFormError(null)
  }

  function submitClose(e: FormEvent, alert: AlertDetail) {
    e.preventDefault()
    if (!action) {
      setFormError('Ne yaptığınızı seçin.')
      return
    }
    if (note.trim().length < 3) {
      setFormError('Kısa bir not yazın (en az 3 karakter).')
      return
    }
    act(alert, 'resolve', { resolution_action: action, review_note: note.trim() })
  }

  const hasUrgent = shown.some((a) => a.severity === 'URGENT' && a.status !== 'RESOLVED')
  const tabs: [Tab, string][] = isDoctor
    ? [['action', 'İşlem bekleyenler'], ['open', 'Tüm açık uyarılar'], ['closed', 'Kapatılanlar']]
    : [['open', 'Açık uyarılar'], ['closed', 'Kapatılanlar']]

  return (
    <section>
      {!fixedPatientId && <h1>{isDoctor ? 'Uyarılar' : 'Uyarılarım'}</h1>}
      {!fixedPatientId && <p className="muted">
        {isDoctor
          ? 'Atandığınız hastaların uyarıları. “Ele al”a basın, ne yaptığınızı seçip kısa bir notla kapatın.'
          : 'Ölçümlere göre oluşan uyarılar. Her uyarı doktorunuza da iletilir.'}
      </p>}
      {patientFilter && !fixedPatientId && (
        <p className="hint">
          Yalnızca <strong>{patientName ?? 'seçilen hasta'}</strong> gösteriliyor.
        </p>
      )}

      <div className="filter-row" role="tablist" aria-label="Uyarı listesi">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            className={`btn btn-small ${tab === key ? 'btn-primary' : 'btn-light'}`}
            onClick={() => { setTab(key); setAlerts(null); setClosingId(null) }}>
            {label}
          </button>
        ))}
        {lastLoad && (
          <span className="refresh-note">
            Liste kendini yeniliyor · son: {lastLoad.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })}
          </span>
        )}
      </div>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {alerts === null && !error && <p>Yükleniyor…</p>}
      {alerts && shown.length === 0 && (
        <p className="alert alert-ok">
          {tab === 'action' ? 'İşlem bekleyen uyarı yok.' : tab === 'closed' ? 'Kapatılmış uyarı yok.' : 'Açık uyarı yok.'}
        </p>
      )}

      {hasUrgent && !isDoctor && (
        <p className="alert alert-error" role="alert">
          Kendinizi kötü hissediyorsanız beklemeyin, <strong>112</strong>&apos;yi arayın. Bu sistem tanı koymaz ve acil
          yardım yerine geçmez.
        </p>
      )}

      <ul className="alert-list">
        {shown.map((a) => {
          const state = alertStateText(a, isDoctor)
          const stateClass =
            a.status === 'RESOLVED' ? 'alert-state-done' : a.waiting_doctor ? 'alert-state-waiting' : 'alert-state-review'
          const others = a.seen_by.filter((s) => s.user_id !== user?.user_id)
          return (
            <li key={a.alert_id} className={`alert-item sev-${a.severity.toLowerCase()}`}>
              <div className="alert-top">
                <strong>{SEVERITY_LABEL[a.severity]}</strong>
                <span className={`badge alert-state ${stateClass}`}>{state}</span>
                {a.occurrence_count > 1 && <span className="muted">{a.occurrence_count} kez tekrarlandı</span>}
              </div>
              <p className="alert-message">{a.message}</p>
              <p className="hint">
                {user?.role !== 'HASTA' && <>Hasta: <strong>{a.patient_name}</strong> · </>}
                {READING_LABELS[a.reading_type]} · {formatTime(a.generated_at)}
                {isDoctor && a.rule_name && <> · Kural: {a.rule_name}</>}
              </p>

              {a.unwell_reported_at && (
                <p className="unwell-flag" role="status">
                  ⚠ {user?.role === 'HASTA' ? 'Kendinizi kötü hissettiğinizi bildirdiniz' : 'Hasta kendini kötü hissettiğini bildirdi'} ·{' '}
                  {formatTime(a.unwell_reported_at)}
                </p>
              )}
              {others.length > 0 && (
                <ul className="seen-list" aria-label="Görenler">
                  {others.map((s) => (
                    <li key={s.user_id}>
                      {s.full_name} ({roleShort(s.role)}) gördü · {formatTime(s.seen_at)}
                    </li>
                  ))}
                </ul>
              )}
              {a.reviewed_at && (
                <p className="hint">
                  {a.status === 'RESOLVED' ? 'Kapatan' : 'İnceleyen'}: {a.reviewed_by_name} · {formatTime(a.reviewed_at)}
                </p>
              )}
              {a.resolution_action && (
                <p className="review-note">
                  <strong>{RESOLUTION_LABEL[a.resolution_action]}</strong>
                  {a.review_note && <> — {a.review_note}</>}
                </p>
              )}
              {!a.resolution_action && a.review_note && <p className="review-note">Doktor notu: {a.review_note}</p>}

              <div className="card-actions">
                {!isDoctor && a.status !== 'RESOLVED' && <PatientSteps alert={a} isPatient={user?.role === 'HASTA'} />}
                {a.can_report_unwell && !a.unwell_reported_at && (
                  <button type="button" className="btn btn-light btn-big btn-unwell" disabled={busyId === a.alert_id}
                    onClick={() => act(a, 'unwell')}>
                    {user?.role === 'HASTA' ? 'Kendimi kötü hissediyorum' : 'Hasta kendini kötü hissediyor'}
                  </button>
                )}
                {isDoctor && a.status !== 'RESOLVED' && a.patient_phone && (
                  <a className="btn btn-light" href={`tel:${a.patient_phone}`}>Hastayı ara</a>
                )}
                {a.can_take && (
                  <button type="button" className="btn btn-primary btn-big" disabled={busyId === a.alert_id}
                    onClick={() => act(a, 'take')}>
                    Ele al
                  </button>
                )}
                {a.can_resolve && closingId !== a.alert_id && (
                  <button type="button" className="btn btn-primary" onClick={() => openClose(a.alert_id)}>
                    Sonucu yaz ve kapat
                  </button>
                )}
              </div>

              {a.can_resolve && closingId === a.alert_id && (
                <form className="close-form" onSubmit={(e) => submitClose(e, a)} noValidate>
                  <fieldset className="action-choices">
                    <legend>Ne yaptınız?</legend>
                    {ACTIONS.map((key) => (
                      <label key={key}>
                        <input type="radio" name={`action-${a.alert_id}`} value={key} checked={action === key}
                          onChange={() => { setAction(key); setFormError(null) }} />
                        {RESOLUTION_LABEL[key]}
                      </label>
                    ))}
                  </fieldset>
                  <label htmlFor={`note-${a.alert_id}`}>Kısa not</label>
                  <textarea id={`note-${a.alert_id}`} rows={3} maxLength={2000} value={note}
                    aria-invalid={formError !== null} aria-describedby={formError ? `form-err-${a.alert_id}` : undefined}
                    placeholder="Hasta arandı, değer tekrar ölçtürüldü."
                    onChange={(e) => { setNote(e.target.value); setFormError(null) }} />
                  {formError && <p id={`form-err-${a.alert_id}`} className="field-error">{formError}</p>}
                  <div className="card-actions">
                    <button type="submit" className="btn btn-primary" disabled={busyId === a.alert_id}>Kapat</button>
                    <button type="button" className="btn btn-light" onClick={() => setClosingId(null)}>Vazgeç</button>
                  </div>
                </form>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

// Hasta ve yakın için önem derecesine göre işe yarar adımlar (Proje 3).
// Telefonda "ara" bağlantıları doğrudan arama başlatır.
function PatientSteps({ alert, isPatient }: { alert: AlertDetail; isPatient: boolean }) {
  const urgent = alert.severity === 'URGENT' || alert.unwell_reported_at !== null
  const remeasure = `/olcumler?hasta=${alert.patient_id}`
  return (
    <>
      {urgent && (
        <a className="btn btn-call112 btn-big" href="tel:112">
          112&apos;yi ara
        </a>
      )}
      {isPatient && urgent && alert.emergency_contact_phone && (
        <a className="btn btn-primary btn-big" href={`tel:${alert.emergency_contact_phone}`}>
          {alert.emergency_contact_name ? `Ara: ${alert.emergency_contact_name}` : 'Yakınımı ara'}
        </a>
      )}
      {!isPatient && alert.patient_phone && (
        <a className="btn btn-primary btn-big" href={`tel:${alert.patient_phone}`}>
          Hastayı ara
        </a>
      )}
      {!urgent && (
        <Link className="btn btn-primary btn-big" to={remeasure}>
          {isPatient ? 'Tekrar ölç' : 'Tekrar ölçüm gir'}
        </Link>
      )}
    </>
  )
}
