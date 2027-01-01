import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ALERTS_CHANGED_EVENT, apiGet, apiPost, type AlertDetail } from '../api/client'
import { SEVERITY_LABEL, alertStateText, formatTime } from '../api/alertLabels'

const LIMIT = 5
const urgent = (a: AlertDetail) => a.severity === 'URGENT' || !!a.unwell_reported_at
const recent = (a: AlertDetail) => a.last_occurrence_at || a.generated_at
const notify = () => window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT))

function AlertCard({ alert: a, onUpdate }: {
  alert: AlertDetail
  onUpdate: (updated: AlertDetail) => void
}) {
  const message = useRef<HTMLParagraphElement>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const phone = a.emergency_contact_phone?.replace(/[\s().-]/g, '') ?? ''

  // Listede bulunmak tek başına görülme sayılmaz. Arka plandaki sekmeyi de atla.
  useEffect(() => {
    const node = message.current
    if (!node || a.seen_by_me || !a.can_acknowledge || !window.IntersectionObserver) return
    let visible = false
    let sent = false
    function record() {
      if (sent || !visible || document.hidden) return
      sent = true
      apiPost<{ recorded: number }>('/alerts/seen', { alert_ids: [a.alert_id] })
        .then(notify)
        .catch(() => { sent = false })
    }
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting && entry.intersectionRatio >= 0.5
      record()
    }, { threshold: 0.5 })
    observer.observe(node)
    document.addEventListener('visibilitychange', record)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', record)
    }
  }, [a.alert_id, a.seen_by_me, a.can_acknowledge])

  async function report() {
    if (busy) return
    setBusy(true)
    setFailed(false)
    try {
      const updated = await apiPost<AlertDetail>('/alerts/' + a.alert_id + '/unwell')
      onUpdate(updated)
      notify()
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className={'alert-item sev-' + a.severity.toLowerCase()}>
      <div className="alert-top">
        <strong>{SEVERITY_LABEL[a.severity]}</strong>
        <span className="badge badge-status">{a.status === 'UNDER_REVIEW' ? alertStateText(a, false) : 'Açık'}</span>
        {a.occurrence_count > 1 && <span className="muted">{a.occurrence_count} kez</span>}
      </div>
      <p ref={message}>{a.message}</p>
      <span className="hint">{formatTime(recent(a))}</span>
      {a.unwell_reported_at && <p role="status">Kendinizi kötü hissettiğiniz kaydedildi.</p>}
      {failed && <p role="alert">Bildirim doğrulanamadı. Uyarılarım sayfasından kontrol edin.</p>}
      <div className="card-actions">
        {urgent(a) ? (
          <>
            <a className="btn btn-call112 btn-big" href="tel:112">112&apos;yi ara</a>
            {/^\+?\d{7,15}$/.test(phone) && (
              <a className="btn btn-primary btn-big" href={'tel:' + phone}>Yakınımı ara</a>
            )}
          </>
        ) : (
          <Link className="btn btn-primary btn-big" to={'/olcumler?hasta=' + a.patient_id}>Tekrar ölç</Link>
        )}
        {a.can_report_unwell && !a.unwell_reported_at && (
          <button type="button" className="btn btn-light btn-big btn-unwell" disabled={busy} onClick={report}>
            {busy ? 'Gönderiliyor…' : 'Kendimi kötü hissediyorum'}
          </button>
        )}
      </div>
    </li>
  )
}

export default function PatientAlerts() {
  const [alerts, setAlerts] = useState<AlertDetail[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let active = true
    apiGet<AlertDetail[]>('/alerts?only_open=true')
      .then((items) => { if (active) setAlerts(items) })
      .catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [])

  const open = alerts?.filter(a => a.status !== 'RESOLVED').sort((a, b) =>
    Number(urgent(b)) - Number(urgent(a)) || recent(b).localeCompare(recent(a)) || b.alert_id - a.alert_id
  )
  function update(item: AlertDetail) {
    setAlerts(list => list && list.map(a => a.alert_id === item.alert_id ? item : a))
  }

  return (
    <section aria-labelledby="patient-alerts-title">
      <div className="dash-head">
        <h2 id="patient-alerts-title">Açık uyarılar{open && ' (' + open.length + ')'}</h2>
        <Link className="btn btn-light" to="/uyarilar">Tüm uyarılarım</Link>
      </div>
      <p className="hint">Bu bilgiler tanı yerine geçmez. Sistem müdahale garantisi vermez.</p>
      {failed ? <p className="alert alert-error" role="alert">Uyarılar yüklenemedi.</p>
        : !open ? <p>Yükleniyor…</p>
        : open.length === 0 ? <p className="alert alert-ok">Açık uyarınız yok.</p> : (
          <>
            {open.some(urgent) && (
              <p className="alert alert-error" role="alert">Acil durumda 112’yi arayın. Bildirim göndermek ambulans çağırmaz.</p>
            )}
            {open.length > LIMIT && <p>İlk {LIMIT} uyarı gösteriliyor. Acil uyarılar en üstte.</p>}
            <ul className="alert-list">
              {open.slice(0, LIMIT).map(a => <AlertCard key={a.alert_id} alert={a} onUpdate={update} />)}
            </ul>
          </>
        )}
    </section>
  )
}
