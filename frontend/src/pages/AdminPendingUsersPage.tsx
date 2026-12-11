import { useCallback, useEffect, useState } from 'react'
import { ApiError, apiGet, apiPost, type DecisionResult, type PendingUser } from '../api/client'
import { ROLE_LABELS } from '../auth/roles'

// Yönetici: onay bekleyen hesaplar (DC-06, FR-01).
// Rol bir taleptir; yönetici özellikle doktorun ruhsat bilgisini kontrol ederek onaylar.
export default function AdminPendingUsersPage() {
  const [users, setUsers] = useState<PendingUser[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)

  const load = useCallback(() => {
    setError(null)
    apiGet<PendingUser[]>('/admin/pending-users')
      .then(setUsers)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Liste yüklenemedi.'))
  }, [])

  useEffect(load, [load])

  async function decide(user: PendingUser, action: 'approve' | 'reject') {
    if (action === 'reject' && !window.confirm(`${user.full_name} adlı kişinin kayıt talebi reddedilsin mi?`)) return
    setBusyId(user.user_id)
    setError(null)
    setNotice(null)
    try {
      const res = await apiPost<DecisionResult>(`/admin/users/${user.user_id}/${action}`)
      setNotice(res.message)
      setUsers((list) => (list ?? []).filter((u) => u.user_id !== user.user_id))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section>
      <h1>Onay bekleyen hesaplar</h1>
      <p className="muted">
        Yeni kayıtlar pasif açılır. Talep edilen rolü kontrol edip onaylayın; doktorlar için ruhsat numarasını doğrulayın.
      </p>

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

      {users === null && !error && <p>Yükleniyor…</p>}
      {users && users.length === 0 && <p className="alert alert-ok">Onay bekleyen hesap yok.</p>}

      {users && users.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Ad soyad</th>
                <th>E-posta / telefon</th>
                <th>Talep edilen rol</th>
                <th>Doktor bilgileri</th>
                <th>Kayıt tarihi</th>
                <th>İşlem</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.user_id}>
                  <td>{u.full_name}</td>
                  <td>
                    {u.email}
                    {u.phone && (
                      <>
                        <br />
                        {u.phone}
                      </>
                    )}
                  </td>
                  <td>
                    <span className="badge badge-ok">{ROLE_LABELS[u.requested_role]}</span>
                  </td>
                  <td>
                    {u.requested_role === 'DOKTOR' ? (
                      <>
                        Ruhsat: <strong>{u.license_no}</strong>
                        <br />
                        {u.specialty}
                        {u.institution ? ` · ${u.institution}` : ''}
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>{new Date(u.created_at + 'Z').toLocaleString('tr-TR')}</td>
                  <td className="actions">
                    <button
                      type="button"
                      className="btn btn-primary btn-small"
                      disabled={busyId === u.user_id}
                      onClick={() => decide(u, 'approve')}
                    >
                      Onayla
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-small"
                      disabled={busyId === u.user_id}
                      onClick={() => decide(u, 'reject')}
                    >
                      Reddet
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
