import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, type AdminDashboardData, type AssignmentOptions, type DoctorAssignment, type Role } from '../api/client'
import { ROLE_LABELS } from '../auth/roles'

import { unassignedPatients } from '../api/unassignedPatients'

// B3: Yönetici paneli (FR-43). Diamond Code kararı: yalnızca hesap ve atama bilgileri, bekleyen hesaplar,
// başarısız girişler ve yedek durumu. Uyarı sayısı ve hiçbir sağlık verisi gösterilmez (BR-27).

const ROLES: Role[] = ['HASTA', 'DOKTOR', 'BAKICI', 'YONETICI']

function UnassignedCard() {
  const [patients, setPatients] = useState<AssignmentOptions['patients'] | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    Promise.all([
      apiGet<AssignmentOptions>('/admin/assignments/options'),
      apiGet<DoctorAssignment[]>('/admin/assignments?only_active=true'),
    ]).then(([options, rows]) => {
      if (active) setPatients(unassignedPatients(options, rows))
    }).catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [attempt])

  return (
    <section aria-labelledby="no-doctor" className={patients?.length ? 'stat-card stat-warn' : 'stat-card'}>
      <span className="stat-label" id="no-doctor">Doktoru olmayan hastalar</span>
      {failed ? (
        <>
          <p role="alert">Atama bilgileri yüklenemedi.</p>
          <button type="button" className="btn btn-light" onClick={() => {
            setFailed(false)
            setAttempt(n => n + 1)
          }}>Tekrar dene</button>
        </>
      ) : !patients ? <span>Yükleniyor…</span> : (
        <>
          <strong className="stat-value">{patients.length}</strong>
          {patients.length === 0 ? <span>Atama bekleyen hasta yok.</span> : (
            <>
              <details>
                <summary>İsimleri göster</summary>
                <ul className="stat-list" style={{ maxHeight: '12rem', overflow: 'auto', overflowWrap: 'anywhere' }}>
                  {patients.map(p => <li key={p.patient_id}>{p.full_name}</li>)}
                </ul>
              </details>
              <Link to="/yonetici/doktor-atamalari?doktorsuz=1">Doktor ata →</Link>
            </>
          )}
        </>
      )}
    </section>
  )
}

export default function AdminDashboardPage() {
  const [data, setData] = useState<AdminDashboardData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    apiGet<AdminDashboardData>('/admin/dashboard')
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Panel yüklenemedi.'))
  }, [])

  if (error) return <p className="alert alert-error" role="alert">{error}</p>
  if (!data) return <p>Yükleniyor…</p>

  const backupText =
    data.backup.last_backup_at !== null
      ? new Date(data.backup.last_backup_at + 'Z').toLocaleString('tr-TR')
      : 'Yapılandırılmadı'

  return (
    <section>
      <h2>Yönetici paneli</h2>

      <div className="stat-grid">
        <UnassignedCard />
        <div className="stat-card">
          <span className="stat-label">Aktif kullanıcı</span>
          <strong className="stat-value">{data.total_active_users}</strong>
          <ul className="stat-list">
            {ROLES.map((r) => (
              <li key={r}>
                {ROLE_LABELS[r]}: <strong>{data.users_by_role[r] ?? 0}</strong>
              </li>
            ))}
          </ul>
        </div>

        <div className={`stat-card ${data.pending_accounts > 0 ? 'stat-warn' : ''}`}>
          <span className="stat-label">Onay bekleyen hesap</span>
          <strong className="stat-value">{data.pending_accounts}</strong>
          <Link to="/yonetici/onay-bekleyenler">Hesapları incele →</Link>
        </div>

        <div className={`stat-card ${data.failed_logins_24h > 0 ? 'stat-bad' : ''}`}>
          <span className="stat-label">Başarısız giriş (son 24 saat)</span>
          <strong className="stat-value">{data.failed_logins_24h}</strong>
        </div>

        <div className="stat-card">
          <span className="stat-label">Son yedek</span>
          <strong className="stat-value stat-text">{backupText}</strong>
          <span className="hint">{data.backup.note}</span>
        </div>
      </div>

      <h3>Son başarısız giriş denemeleri</h3>
      {data.recent_failed_logins.length === 0 ? (
        <p className="alert alert-ok">Başarısız giriş denemesi kaydı yok.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Zaman</th>
                <th>Hesap</th>
                <th>Sonuç</th>
                <th>Neden</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {data.recent_failed_logins.map((f, i) => (
                <tr key={`${f.occurred_at}-${i}`}>
                  <td>{new Date(f.occurred_at + 'Z').toLocaleString('tr-TR')}</td>
                  <td>{f.email ?? <span className="muted">Bilinmeyen hesap</span>}</td>
                  <td>
                    <span className={f.outcome === 'DENIED' ? 'badge badge-warn' : 'badge badge-error'}>
                      {f.outcome === 'DENIED' ? 'Engellendi' : 'Başarısız'}
                    </span>
                  </td>
                  <td>{f.reason ?? '—'}</td>
                  <td>{f.ip_address ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="hint">Yönetici paneli sağlık verisi göstermez; yalnızca hesap ve sistem bilgileri yer alır.</p>
    </section>
  )
}
