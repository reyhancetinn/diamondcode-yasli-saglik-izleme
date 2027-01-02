import { useState, type FormEvent } from 'react'
import { ApiError, apiPost } from '../api/client'
import PasswordInput from './PasswordInput'

// İ-7: Profil sayfasında şifre değiştirme. Kurallar kayıttakiyle aynı (FR-04):
// en az 12 karakter, en az bir harf ve bir rakam.
export default function ChangePasswordForm() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setNotice(null)
    if (!current || !next) {
      setError('Mevcut ve yeni şifrenizi yazın.')
      return
    }
    if (next !== repeat) {
      setError('Yeni şifre ile tekrarı aynı değil.')
      return
    }
    setBusy(true)
    try {
      const res = await apiPost<{ message: string }>('/auth/change-password', {
        current_password: current,
        new_password: next,
      })
      setNotice(res.message)
      setCurrent('')
      setNext('')
      setRepeat('')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Şifre değiştirilemedi.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-card change-password" onSubmit={onSubmit} noValidate aria-labelledby="change-password-title">
      <h2 id="change-password-title">Şifre değiştir</h2>
      <label htmlFor="current-password">Mevcut şifre</label>
      <PasswordInput id="current-password" autoComplete="current-password" value={current} onChange={setCurrent} />
      <label htmlFor="new-password">Yeni şifre</label>
      <PasswordInput id="new-password" autoComplete="new-password" value={next} onChange={setNext} />
      <p className="hint">En az 12 karakter; en az bir harf ve bir rakam.</p>
      <label htmlFor="new-password-repeat">Yeni şifre (tekrar)</label>
      <PasswordInput id="new-password-repeat" autoComplete="new-password" value={repeat} onChange={setRepeat} />
      {error && (
        <p className="alert alert-error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="alert alert-ok" role="status">
          {notice}
        </p>
      )}
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? 'Değiştiriliyor…' : 'Şifreyi değiştir'}
      </button>
    </form>
  )
}
