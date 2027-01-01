import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ApiError, apiGet, apiPatch, apiPost,
  type CaregiverAssignment, type CaregiverFound, type CaregiverPermissions,
} from '../api/client'
import { NO_PERMISSIONS, PERMISSION_LABELS, PERMISSION_ORDER, PERMISSION_PACKAGES } from '../auth/caregiverPermissions'

// E3: Hastanın "Bakıcılarım" sayfası (FR-11, BR-24).
// Bakıcı e-postayla aranır, 4 izinden istenenler verilir (hepsi başta kapalı),
// sonradan değiştirilir veya tamamen geri alınır. Doktor atamasına burada dokunulmaz.

function PermissionBoxes({
  value,
  onChange,
  disabled,
}: {
  value: CaregiverPermissions
  onChange: (next: CaregiverPermissions) => void
  disabled?: boolean
}) {
  const selected = PERMISSION_PACKAGES.find((pack) =>
    PERMISSION_ORDER.every((key) => pack.permissions[key] === value[key]),
  )

  return (
    <fieldset className="perm-list" disabled={disabled}>
      <legend>Verilecek izinler</legend>
      <label className="inline-label">
        İzin paketi
        <select
          value={selected?.id ?? 'custom'}
          onChange={(event) => {
            const pack = PERMISSION_PACKAGES.find((item) => item.id === event.target.value)
            if (pack) onChange({ ...pack.permissions })
          }}
        >
          {PERMISSION_PACKAGES.map((pack) => (
            <option key={pack.id} value={pack.id}>{pack.label}</option>
          ))}
          {!selected && <option value="custom">Özel seçim</option>}
        </select>
      </label>
      <p className="hint">Bir paket seçin veya izinleri tek tek işaretleyin. Kaydetmeden önce seçiminizi kontrol edin.</p>
      {PERMISSION_ORDER.map((key) => (
        <label key={key} className="perm-item">
          <input
            type="checkbox"
            checked={value[key]}
            onChange={(e) => onChange({ ...value, [key]: e.target.checked })}
          />
          {PERMISSION_LABELS[key]}
        </label>
      ))}
    </fieldset>
  )
}

function CaregiverCard({
  item,
  busy,
  onSave,
  onRevoke,
}: {
  item: CaregiverAssignment
  busy: boolean
  onSave: (item: CaregiverAssignment, perms: CaregiverPermissions) => void
  onRevoke: (item: CaregiverAssignment) => void
}) {
  const saved: CaregiverPermissions = {
    can_view_readings: item.can_view_readings,
    can_view_labs: item.can_view_labs,
    can_receive_alerts: item.can_receive_alerts,
    can_enter_readings: item.can_enter_readings,
  }
  const [draft, setDraft] = useState<CaregiverPermissions>(saved)
  const changed = PERMISSION_ORDER.some((k) => draft[k] !== saved[k])

  return (
    <article className="card">
      <h3>{item.caregiver_name}</h3>
      <p className="muted">{item.caregiver_email}</p>
      <PermissionBoxes value={draft} onChange={setDraft} disabled={busy} />
      <div className="card-actions">
        <button type="button" className="btn btn-primary btn-small" disabled={!changed || busy} onClick={() => onSave(item, draft)}>
          Değişiklikleri kaydet
        </button>
        <button type="button" className="btn btn-danger btn-small" disabled={busy} onClick={() => onRevoke(item)}>
          İzni geri al
        </button>
      </div>
    </article>
  )
}

type Invite = CaregiverPermissions & { id: number; expires_at: string }
type CreatedInvite = Invite & { code: string }

function InviteManager({ refresh }: { refresh: () => void }) {
  const [permissions, setPermissions] = useState<CaregiverPermissions>(NO_PERMISSIONS)
  const [pending, setPending] = useState<Invite[] | null>(null)
  const [created, setCreated] = useState<CreatedInvite | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const reload = useCallback(async () => {
    setBusy(true)
    setError('')
    setCreated(null)
    try {
      setPending(await apiGet<Invite[]>('/patients/me/invites'))
    } catch {
      setPending(null)
      setError('Davetler yüklenemedi.')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

  async function create() {
    setBusy(true)
    setError('')
    try {
      const result = await apiPost<CreatedInvite>('/patients/me/invites', permissions)
      setCreated(result)
      setPending(list => [{ id: result.id, expires_at: result.expires_at, ...permissions }, ...(list ?? [])])
      setPermissions(NO_PERMISSIONS)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Kod oluşturulamadı. Davetleri yenileyin.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel(id: number) {
    setBusy(true)
    setError('')
    try {
      await apiPost('/patients/me/invites/' + id + '/cancel')
      setPending(list => list?.filter(invite => invite.id !== id) ?? null)
      if (created?.id === id) setCreated(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Davet iptal edilemedi. Davetleri yenileyin.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card" aria-label="Bakıcı davetleri">
      <h3>Yakınını kodla davet et</h3>
      <p>6 haneli kod 24 saat geçerlidir ve bir kez kullanılabilir. Yalnızca güvendiğiniz kişiye iletin.</p>
      <p>Yakınınız bakıcı hesabıyla giriş yapıp panelindeki “Davet kodu gir” bölümünü kullanabilir.</p>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {pending && !created && (
        <>
          <PermissionBoxes value={permissions} onChange={setPermissions} disabled={busy} />
          <button type="button" className="btn btn-primary" onClick={create} disabled={busy}>Kod oluştur</button>
        </>
      )}
      {created && (
        <div role="status" className="alert alert-ok">
          <strong style={{ overflowWrap: 'anywhere', userSelect: 'all' }}>{created.code}</strong>
          <p>Bu kod yalnızca şimdi gösterilir. Bölümü kapatmadan veya yenilemeden önce kopyalayın.</p>
          <button className="btn btn-light" type="button" onClick={() => setCreated(null)}>Kodu gizle</button>
        </div>
      )}
      <h3>Bekleyen davetler</h3>
      {pending?.length === 0 && <p>Bekleyen davetiniz yok.</p>}
      {pending?.map(invite => (
        <div className="card" key={invite.id}>
          <strong>Davet #{invite.id}</strong>
          <p>Son kullanım · {new Date(invite.expires_at).toLocaleString('tr-TR')}</p>
          <p>{PERMISSION_ORDER.filter(k => invite[k]).map(k => PERMISSION_LABELS[k]).join(' · ') || 'Tüm izinler kapalı'}</p>
          <button type="button" className="btn btn-light" disabled={busy} onClick={() => cancel(invite.id)}>Daveti iptal et</button>
        </div>
      ))}
      <button className="btn btn-light" type="button" disabled={busy} onClick={() => { void reload(); refresh() }}>
        Davetleri ve bakıcıları yenile
      </button>
    </section>
  )
}

export default function CaregiversPage() {
  const [inviting, setInviting] = useState(false)
  const [items, setItems] = useState<CaregiverAssignment[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [email, setEmail] = useState('')
  const [found, setFound] = useState<CaregiverFound | null>(null)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [newPerms, setNewPerms] = useState<CaregiverPermissions>(NO_PERMISSIONS)

  const load = useCallback(() => {
    apiGet<CaregiverAssignment[]>('/patients/me/caregivers')
      .then(setItems)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Bakıcı listesi yüklenemedi.'))
  }, [])

  useEffect(load, [load])

  async function search(e: FormEvent) {
    e.preventDefault()
    setFound(null)
    setSearchError(null)
    setNotice(null)
    setError(null)
    setNewPerms(NO_PERMISSIONS)
    setBusy(true)
    try {
      setFound(await apiGet<CaregiverFound>(`/caregivers/search?email=${encodeURIComponent(email.trim())}`))
    } catch (err) {
      setSearchError(err instanceof ApiError ? err.message : 'Arama yapılamadı.')
    } finally {
      setBusy(false)
    }
  }

  async function grant() {
    if (!found) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await apiPost<CaregiverAssignment>('/patients/me/caregivers', { caregiver_user_id: found.user_id, ...newPerms })
      setNotice(`${found.full_name} için izinler verildi.`)
      setFound(null)
      setEmail('')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İzin verilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function save(item: CaregiverAssignment, perms: CaregiverPermissions) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await apiPatch<CaregiverAssignment>(`/caregiverassignments/${item.assignment_id}`, perms)
      setNotice(`${item.caregiver_name} için izinler güncellendi.`)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İzinler kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function revoke(item: CaregiverAssignment) {
    if (!window.confirm(`${item.caregiver_name} için tüm izinler geri alınsın mı?`)) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await apiPost<CaregiverAssignment>(`/caregiverassignments/${item.assignment_id}/revoke`)
      setNotice(`${item.caregiver_name} için izinler geri alındı.`)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İzin geri alınamadı.')
    } finally {
      setBusy(false)
    }
  }

  const active = items?.filter((i) => i.status === 'ACTIVE') ?? []
  const ended = items?.filter((i) => i.status === 'ENDED') ?? []

  return (
    <section>
      <h1>Bakıcılarım</h1>
      <p className="muted">
        Yakınınızın veya bakıcınızın hangi bilgilerinizi görebileceğine siz karar verirsiniz. Tüm izinler başlangıçta
        kapalıdır ve istediğiniz zaman değiştirebilir ya da geri alabilirsiniz.
      </p>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}

      <button className="btn btn-primary" type="button" aria-expanded={inviting} onClick={() => setInviting(!inviting)}>
        {inviting ? 'Davet bölümünü kapat' : 'Davet kodu oluştur veya yönet'}
      </button>
      {inviting && <InviteManager refresh={load} />}

      <h2>Yeni bakıcı ekle</h2>
      <form className="search-form" onSubmit={search}>
        <label htmlFor="caregiver-email">Bakıcının kayıtlı e-posta adresi</label>
        <div className="search-row">
          <input
            id="caregiver-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="ornek@eposta.com"
            required
          />
          <button type="submit" className="btn btn-primary search-btn" disabled={busy || email.trim().length < 3}>
            Ara
          </button>
        </div>
        <p className="hint">Yakınınızın sisteme bakıcı hesabıyla kayıt olmuş olması gerekir.</p>
      </form>
      {searchError && <p className="alert alert-error" role="alert">{searchError}</p>}

      {found && (
        <article className="card card-found">
          <h3>{found.full_name}</h3>
          <p className="muted">{found.email}</p>
          <PermissionBoxes value={newPerms} onChange={setNewPerms} disabled={busy} />
          <div className="card-actions">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={grant}>
              İzin ver
            </button>
            <button type="button" className="btn btn-light" disabled={busy} onClick={() => setFound(null)}>
              Vazgeç
            </button>
          </div>
        </article>
      )}

      <h2>İzin verdiğim kişiler</h2>
      {items === null && !error && <p>Yükleniyor…</p>}
      {items && active.length === 0 && <p className="alert alert-ok">Şu anda izin verdiğiniz bir bakıcı yok.</p>}
      <div className="card-grid">
        {active.map((item) => (
          <CaregiverCard
            key={`${item.assignment_id}-${PERMISSION_ORDER.map((k) => +item[k]).join('')}`}
            item={item}
            busy={busy}
            onSave={save}
            onRevoke={revoke}
          />
        ))}
      </div>

      {ended.length > 0 && (
        <>
          <h2>Geri alınan izinler</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Bakıcı</th>
                  <th>Başlangıç</th>
                  <th>Geri alındı</th>
                </tr>
              </thead>
              <tbody>
                {ended.map((i) => (
                  <tr key={i.assignment_id}>
                    <td>
                      {i.caregiver_name}
                      <br />
                      <span className="muted">{i.caregiver_email}</span>
                    </td>
                    <td>{new Date(i.start_date).toLocaleDateString('tr-TR')}</td>
                    <td>{i.end_date ? new Date(i.end_date).toLocaleDateString('tr-TR') : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
