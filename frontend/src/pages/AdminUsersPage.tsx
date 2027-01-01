import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, apiGet, apiPost, type Role } from '../api/client'
import { ROLE_LABELS } from '../auth/roles'
import { useAuth } from '../auth/AuthContext'

// FR-07: Hesap yönetimi (yalnızca yönetici).
// - Aktif hesap askıya alınır: açık oturumu hemen sonlanır, yeniden giriş yapamaz.
//   CR-07: Aktif hastası olan doktor askıya alınırken hastaları başka bir doktora devredilir.
// - Askıdaki hesap yeniden etkinleştirilir.
// - CR-07: Şifresini unutan kullanıcı için tek kullanımlık sıfırlama bağlantısı oluşturulur.
// - CR-07: Rol değiştirme kaldırıldı.
// - Yönetici kendi hesabını askıya alamaz.
// - Bu ekranda sağlık verisi yoktur (BR-27); doktor için yalnızca hasta SAYISI gösterilir.

type Status = 'ACTIVE' | 'PENDING' | 'SUSPENDED' | 'REJECTED'
type UserRow = {
  user_id: number
  full_name: string
  email: string
  role: Role
  status: Status
  created_at: string
  last_login_at: string | null
}
type ResetLink = { user_id: number; link: string; valid_hours: number; message: string }

const STATUS_LABEL: Record<Status, string> = {
  ACTIVE: 'Aktif',
  PENDING: 'Onay bekliyor',
  SUSPENDED: 'Askıda',
  REJECTED: 'Reddedildi',
}
const STATUS_BADGE: Record<Status, string> = {
  ACTIVE: 'badge-ok',
  PENDING: 'badge-warn',
  SUSPENDED: 'badge-error',
  REJECTED: 'badge-muted',
}

function fmt(utc: string | null) {
  return utc ? new Date(utc + 'Z').toLocaleString('tr-TR') : '—'
}

export default function AdminUsersPage() {
  const { user: me } = useAuth()
  const [users, setUsers] = useState<UserRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [query, setQuery] = useState('')

  // Askıya alma paneli
  const [suspending, setSuspending] = useState<UserRow | null>(null)
  const [patientCount, setPatientCount] = useState<number | null>(null)
  const [reason, setReason] = useState('')
  const [transferTo, setTransferTo] = useState<number | ''>('')
  const [panelError, setPanelError] = useState<string | null>(null)

  // Oluşturulan sıfırlama bağlantısı
  const [resetLink, setResetLink] = useState<(ResetLink & { full_name: string }) | null>(null)
  const [copied, setCopied] = useState(false)

  const load = useCallback(() => {
    apiGet<UserRow[]>('/admin/users')
      .then(setUsers)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Kullanıcılar yüklenemedi.'))
  }, [])
  useEffect(load, [load])

  const shown = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('tr-TR')
    return (users ?? []).filter(
      (u) => !q || u.full_name.toLocaleLowerCase('tr-TR').includes(q) || u.email.toLowerCase().includes(q),
    )
  }, [users, query])

  const otherDoctors = useMemo(
    () => (users ?? []).filter((u) => u.role === 'DOKTOR' && u.status === 'ACTIVE' && u.user_id !== suspending?.user_id),
    [users, suspending],
  )

  function clearMessages() {
    setError(null)
    setNotice(null)
    setResetLink(null)
  }

  async function openSuspend(u: UserRow) {
    clearMessages()
    setSuspending(u)
    setReason('')
    setTransferTo('')
    setPanelError(null)
    setPatientCount(null)
    if (u.role === 'DOKTOR') {
      try {
        const res = await apiGet<{ active_patients: number }>(`/admin/users/${u.user_id}/active-patient-count`)
        setPatientCount(res.active_patients)
      } catch (err) {
        setPanelError(err instanceof ApiError ? err.message : 'Hasta sayısı alınamadı.')
      }
    } else {
      setPatientCount(0)
    }
  }

  async function confirmSuspend() {
    if (!suspending) return
    const needsTransfer = (patientCount ?? 0) > 0
    if (needsTransfer && transferTo === '') {
      setPanelError('Hastaların devredileceği doktoru seçin.')
      return
    }
    setBusyId(suspending.user_id)
    setPanelError(null)
    try {
      const res = await apiPost<{ message: string }>(`/admin/users/${suspending.user_id}/suspend`, {
        reason: reason.trim() || null,
        transfer_to_user_id: needsTransfer ? transferTo : null,
      })
      setNotice(res.message)
      setSuspending(null)
      load()
    } catch (err) {
      setPanelError(err instanceof ApiError ? err.message : 'Hesap askıya alınamadı.')
    } finally {
      setBusyId(null)
    }
  }

  async function reactivate(u: UserRow) {
    if (!window.confirm(`${u.full_name} hesabı yeniden etkinleştirilsin mi?`)) return
    clearMessages()
    setBusyId(u.user_id)
    try {
      const res = await apiPost<{ message: string }>(`/admin/users/${u.user_id}/reactivate`)
      setNotice(res.message)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  async function createResetLink(u: UserRow) {
    if (
      !window.confirm(
        `${u.full_name} için şifre sıfırlama bağlantısı oluşturulsun mu? Bağlantıyı kişiye siz ileteceksiniz.`,
      )
    )
      return
    clearMessages()
    setSuspending(null)
    setCopied(false)
    setBusyId(u.user_id)
    try {
      const res = await apiPost<ResetLink>(`/admin/users/${u.user_id}/reset-link`)
      setResetLink({ ...res, full_name: u.full_name })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Bağlantı oluşturulamadı.')
    } finally {
      setBusyId(null)
    }
  }

  async function copyLink() {
    if (!resetLink) return
    try {
      await navigator.clipboard.writeText(resetLink.link)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section>
      <h1>Kullanıcılar</h1>
      <p className="muted">
        Hesapları askıya alabilir, yeniden etkinleştirebilir ve şifresini unutan kullanıcıya sıfırlama bağlantısı
        oluşturabilirsiniz. Yeni doktor kayıtlarının onayı “Onay bekleyenler” ekranındadır.
      </p>

      <label className="inline-label">
        Ara (ad veya e-posta) <input value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>

      {notice && (
        <p className="alert alert-ok" role="status">
          {notice}
        </p>
      )}
      {error && (
        <p className="alert alert-error" role="alert">
          {error}
        </p>
      )}

      {resetLink && (
        <div className="alert alert-ok admin-panel" role="status">
          <p>
            <strong>{resetLink.full_name}</strong> için sıfırlama bağlantısı hazır. {resetLink.message}
          </p>
          <input readOnly value={resetLink.link} aria-label="Sıfırlama bağlantısı" onFocus={(e) => e.target.select()} />
          <div className="admin-panel-actions">
            <button type="button" className="btn btn-primary btn-small" onClick={copyLink}>
              {copied ? 'Kopyalandı' : 'Bağlantıyı kopyala'}
            </button>
            <button type="button" className="btn btn-light btn-small" onClick={() => setResetLink(null)}>
              Kapat
            </button>
          </div>
        </div>
      )}

      {suspending && (
        <div className="alert alert-warn admin-panel" role="dialog" aria-labelledby="suspend-title">
          <h2 id="suspend-title">{suspending.full_name} hesabını askıya al</h2>
          <p>Açık oturumu hemen kapanır ve yeniden giriş yapamaz. Sonra yeniden etkinleştirebilirsiniz.</p>
          {patientCount === null && !panelError && <p>Hasta sayısı kontrol ediliyor…</p>}
          {patientCount !== null && patientCount > 0 && (
            <label>
              <span>
                Bu doktorun <strong>{patientCount}</strong> aktif hastası var. Hastalar şu doktora devredilsin:
              </span>
              <select
                value={transferTo}
                onChange={(e) => setTransferTo(e.target.value ? Number(e.target.value) : '')}
              >
                <option value="">Doktor seçin</option>
                {otherDoctors.map((d) => (
                  <option key={d.user_id} value={d.user_id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {patientCount !== null && patientCount > 0 && otherDoctors.length === 0 && (
            <p>Hastaları devredecek başka aktif doktor yok; bu doktor şu an askıya alınamaz.</p>
          )}
          <label>
            Gerekçe (isteğe bağlı)
            <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={200} />
          </label>
          {panelError && (
            <p className="alert alert-error" role="alert">
              {panelError}
            </p>
          )}
          <div className="admin-panel-actions">
            <button
              type="button"
              className="btn btn-danger btn-small"
              disabled={busyId === suspending.user_id || patientCount === null}
              onClick={confirmSuspend}
            >
              {(patientCount ?? 0) > 0 ? 'Hastaları devret ve askıya al' : 'Askıya al'}
            </button>
            <button type="button" className="btn btn-light btn-small" onClick={() => setSuspending(null)}>
              Vazgeç
            </button>
          </div>
        </div>
      )}

      {users === null && !error && <p>Yükleniyor…</p>}

      {users && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Ad soyad</th>
                <th>E-posta</th>
                <th>Durum</th>
                <th>Rol</th>
                <th>Son giriş</th>
                <th>İşlem</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((u) => {
                const self = u.user_id === me?.user_id
                return (
                  <tr key={u.user_id}>
                    <td>
                      {u.full_name}
                      {self && <span className="hint"> (siz)</span>}
                    </td>
                    <td>{u.email}</td>
                    <td>
                      <span className={`badge ${STATUS_BADGE[u.status]}`}>{STATUS_LABEL[u.status]}</span>
                    </td>
                    <td>{ROLE_LABELS[u.role]}</td>
                    <td>{fmt(u.last_login_at)}</td>
                    <td className="actions">
                      {!self && u.status === 'ACTIVE' && (
                        <>
                          <button
                            type="button"
                            className="btn btn-light btn-small"
                            disabled={busyId === u.user_id}
                            onClick={() => createResetLink(u)}
                          >
                            Şifre sıfırlama bağlantısı
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-small"
                            disabled={busyId === u.user_id}
                            onClick={() => openSuspend(u)}
                          >
                            Askıya al
                          </button>
                        </>
                      )}
                      {u.status === 'SUSPENDED' && (
                        <button
                          type="button"
                          className="btn btn-light btn-small"
                          disabled={busyId === u.user_id}
                          onClick={() => reactivate(u)}
                        >
                          Yeniden etkinleştir
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
