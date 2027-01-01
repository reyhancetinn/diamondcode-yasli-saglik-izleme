import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, apiPost, type CaregiverPatient } from '../api/client'
import { PERMISSION_ORDER, PERMISSION_SHORT } from '../auth/caregiverPermissions'
import './CaregiverPanelPage.css'

type PanelPatient = CaregiverPatient & {
  summary?: {
    open_count: number
    urgent_count: number
    doctors: { name: string; specialty?: string }[]
    patient_phone?: string
  }
}

function PatientCard({ patient: p }: { patient: PanelPatient }) {
  const summary = p.can_receive_alerts ? p.summary : undefined
  const urgent = (summary?.urgent_count ?? 0) > 0
  const phone = summary?.patient_phone?.replace(/[\s().-]/g, '')
  const canCall = summary && summary.open_count > 0 && phone && /^\+?[0-9]{7,15}$/.test(phone)

  return (
    <article className={urgent ? 'card cg-urgent' : 'card'} aria-labelledby={`cg-${p.assignment_id}`}>
      <h3 id={`cg-${p.assignment_id}`}>{p.patient_name}</h3>
      {summary && (
        <>
          <div className="cg-alerts">
            <Link to={`/uyarilar?hasta=${p.patient_id}`}>
              {summary.open_count > 0 ? `${summary.open_count} açık uyarı` : 'Açık uyarı yok'}
              {urgent && <strong> · {summary.urgent_count} acil</strong>}
              <span>Uyarıları gör →</span>
            </Link>
          </div>
          <div className="cg-doctor">
            <strong>{summary.doctors.length > 1 ? 'Takip eden doktorlar' : 'Takip eden doktor'}</strong>
            {summary.doctors.length === 0 && <p>Aktif doktor ataması yok.</p>}
            {summary.doctors.map((doctor, index) => (
              <p key={index}>{doctor.name}{doctor.specialty && ` · ${doctor.specialty}`}</p>
            ))}
          </div>
        </>
      )}
      {p.can_receive_alerts && !summary && <p>Uyarı özeti alınamadı.</p>}
      <div className="card-actions cg-actions">
        {(p.can_view_readings || p.can_enter_readings) && (
          <Link className="btn btn-primary btn-small" to={`/olcumler?hasta=${p.patient_id}`}>
            Ölçümler{p.can_enter_readings ? ' ve ölçüm girişi' : ''}
          </Link>
        )}
        {p.can_view_labs && (
          <Link className="btn btn-light btn-small" to={`/laboratuvar?hasta=${p.patient_id}`}>
            Laboratuvar
          </Link>
        )}
      </div>
      <div className="cg-emergency">
        <strong>Acil durumda</strong>
        <div className="card-actions cg-actions">
          <a className="btn btn-call112 btn-small" href="tel:112">112’yi ara</a>
          {canCall && <a className="btn btn-light btn-small" href={`tel:${phone}`}>Hastayı ara</a>}
        </div>
        {summary && summary.open_count > 0 && !canCall && (
          <p className="hint">Hastanın aranabilir bir telefon numarası yok.</p>
        )}
      </div>
      <details className="cg-permissions">
        <summary>İzinlerim</summary>
        <ul className="perm-status">
          {PERMISSION_ORDER.map((key) => (
            <li key={key} className={p[key] ? 'perm-on' : 'perm-off'}>
              <span>{PERMISSION_SHORT[key]}</span>
              <strong>{p[key] ? 'Açık' : 'Yetki yok'}</strong>
            </li>
          ))}
        </ul>
      </details>
    </article>
  )
}

export default function CaregiverPanelPage() {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [inviteError, setInviteError] = useState('')
  const [accepted, setAccepted] = useState(0)

  async function accept() {
    if (busy || !code.trim()) return
    if (!/^[0-9]{6}$/.test(code.trim())) {
      setInviteError('Lütfen 6 haneli davet kodunu girin.')
      return
    }
    setBusy(true)
    setInviteError('')
    try {
      await apiPost('/caregiver/invites/accept', { code: code.trim() })
      setCode('')
      setAccepted(n => n + 1)
    } catch (err) {
      setInviteError(err instanceof ApiError ? err.message : 'Kod kullanılamadı. Lütfen tekrar deneyin.')
    } finally {
      setBusy(false)
    }
  }

  const [patients, setPatients] = useState<PanelPatient[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    let loading = false
    async function load() {
      if (loading || document.hidden) return
      loading = true
      try {
        const list = await apiGet<PanelPatient[]>('/caregiver/patients?panel=true')
        if (active) {
          setPatients(list)
          setError(null)
        }
      } catch (err) {
        if (active) {
          setPatients(null)
          setError(err instanceof ApiError ? err.message : 'Hasta listesi yüklenemedi.')
        }
      } finally {
        loading = false
      }
    }
    load()
    const timer = window.setInterval(load, 30_000)
    document.addEventListener('visibilitychange', load)
    return () => {
      active = false
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', load)
    }
  }, [accepted])

  return (
    <section className="cg-panel">
      <h2>Baktığınız kişiler</h2>
      <details className="card">
        <summary>Davet kodu gir</summary>
        <form onSubmit={(e) => { e.preventDefault(); void accept() }}>
          <label htmlFor="invite-code">Hastanın paylaştığı kod</label>
          <input id="invite-code" value={code} autoComplete="off" spellCheck={false} inputMode="numeric" placeholder="6 haneli kod"
            onChange={e => { setCode(e.target.value); setInviteError('') }} disabled={busy} />
          <button className="btn btn-primary" type="submit" disabled={busy || !code.trim()}>Daveti kabul et</button>
        </form>
        {inviteError && <p role="alert" className="alert alert-error">{inviteError}</p>}
        {accepted > 0 && !code && !inviteError && <p role="status">Davet kabul edildi.</p>}
      </details>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {patients === null && !error && <p>Yükleniyor…</p>}
      {patients?.length === 0 && <p className="alert alert-ok">Henüz size izin veren bir hasta yok.</p>}
      {patients && patients.length > 0 && (
        <>
          <p className="hint">Doktor bilgileri ve açık uyarılar, uyarı alma izniniz olan kişiler için gösterilir.</p>
          <div className="card-grid">
            {patients.map((p) => <PatientCard key={p.assignment_id} patient={p} />)}
          </div>
        </>
      )}
    </section>
  )
}
