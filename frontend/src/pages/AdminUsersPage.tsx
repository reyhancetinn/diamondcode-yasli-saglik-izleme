import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, apiGet, apiPost, type Role } from '../api/client'
import { ROLE_LABELS } from '../auth/roles'
import { useAuth } from '../auth/AuthContext'

// FR-07: Hesap ve rol yönetimi (yalnızca yönetici).
// - Aktif hesap askıya alınır: açık oturumu hemen sonlanır, yeniden giriş yapamaz.
// - Askıdaki hesap yeniden etkinleştirilir.
// - Rol değiştirilir; hedef rolün zorunlu bilgileri (hasta: doğum tarihi/boy, doktor: ruhsat)
//   yoksa veya aktif ataması varsa backend açıklamalı bir hata döner.
// - Yönetici kendi hesabını askıya alamaz ve rolünü değiştiremez.
// - Bu ekranda sağlık verisi yoktur (BR-27).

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
const ROLES: Role[] = ['HASTA', 'DOKTOR', 'BAKICI', 'YONETICI']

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
  const [roleDraft, setRoleDraft] = useState<Record<number, Role>>({})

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

  async function act(u: UserRow, action: 'suspend' | 'reactivate') {
    let body: unknown = undefined
    if (action === 'suspend') {
      const reason = window.prompt(
        `${u.full_name} hesabı askıya alınsın mı? Açık oturumu hemen kapanır ve giriş yapamaz.\nGerekçe (isteğe bağlı):`,
        '',
      )
      if (reason == null) return
      body = { reason: reason.trim() || null }
    } else if (!window.confirm(`${u.full_name} hesabı yeniden etkinleştirilsin mi?`)) {
      return
    }
    setBusyId(u.user_id)
    setError(null)
    setNotice(null)
    try {
      const res = await apiPost<{ message: string }>(`/admin/users/${u.user_id}/${action}`, body)
      setNotice(res.message)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  async function changeRole(u: UserRow) {
    const next = roleDraft[u.user_id]
    if (!next || next === u.role) return
    if (!window.confirm(`${u.full_name}: rol ${ROLE_LABELS[u.role]} → ${ROLE_LABELS[next]} olarak değiştirilsin mi?`)) return
    setBusyId(u.user_id)
    setError(null)
    setNotice(null)
    try {
      await apiPost<UserRow>(`/admin/users/${u.user_id}/role`, { role: next })
      setNotice(`${u.full_name} kullanıcısının rolü ${ROLE_LABELS[next]} olarak değiştirildi.`)
      setRoleDraft((d) => {
        const copy = { ...d }
        delete copy[u.user_id]
        return copy
      })
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Rol değiştirilemedi.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section>
      <h1>Kullanıcılar</h1>
      <p className="muted">
        Hesapları askıya alabilir, yeniden etkinleştirebilir ve rollerini değiştirebilirsiniz. Yeni kayıtların onayı
        “Onay bekleyenler” ekranındadır.
      </p>

      <label className="inline-label">
        Ara (ad veya e-posta){' '}
        <input value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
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
                const draft = roleDraft[u.user_id] ?? u.role
                const canEditRole = !self && (u.status === 'ACTIVE' || u.status === 'SUSPENDED')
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
                    <td>
                      {canEditRole ? (
                        <span className="role-edit">
                          <select
                            aria-label={`${u.full_name} rolü`}
                            value={draft}
                            onChange={(e) => setRoleDraft((d) => ({ ...d, [u.user_id]: e.target.value as Role }))}
                          >
                            {ROLES.map((r) => (
                              <option key={r} value={r}>
                                {ROLE_LABELS[r]}
                              </option>
                            ))}
                          </select>
                          {draft !== u.role && (
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={busyId === u.user_id}
                              onClick={() => changeRole(u)}
                            >
                              Rolü kaydet
                            </button>
                          )}
                        </span>
                      ) : (
                        ROLE_LABELS[u.role]
                      )}
                    </td>
                    <td>{fmt(u.last_login_at)}</td>
                    <td className="actions">
                      {!self && u.status === 'ACTIVE' && (
                        <button
                          type="button"
                          className="btn btn-danger btn-small"
                          disabled={busyId === u.user_id}
                          onClick={() => act(u, 'suspend')}
                        >
                          Askıya al
                        </button>
                      )}
                      {u.status === 'SUSPENDED' && (
                        <button
                          type="button"
                          className="btn btn-light btn-small"
                          disabled={busyId === u.user_id}
                          onClick={() => act(u, 'reactivate')}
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
