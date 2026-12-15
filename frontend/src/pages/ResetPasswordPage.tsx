import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError, apiPost } from '../api/client'
import PasswordInput from '../components/PasswordInput'

// FR-04: bağlantıdaki belirteçle yeni şifre belirleme. Bağlantı 30 dk geçerli ve tek kullanımlıktır.

export default function ResetPasswordPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (pw.length < 12) return setError('Şifre en az 12 karakter olmalıdır.')
    if (!/[A-Za-zÇĞİÖŞÜçğıöşü]/.test(pw) || !/\d/.test(pw)) return setError('Şifre en az bir harf ve bir rakam içermelidir.')
    if (pw !== pw2) return setError('Şifreler eşleşmiyor.')
    setSending(true)
    try {
      const res = await apiPost<{ message: string }>('/auth/password-reset/confirm', { token, new_password: pw })
      setDone(res.message)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Şifre güncellenemedi.')
    } finally {
      setSending(false)
    }
  }

  if (!token)
    return (
      <section className="form-card">
        <h1>Yeni şifre belirle</h1>
        <p className="alert alert-error">Bağlantı eksik veya hatalı.</p>
        <p className="muted">
          <Link to="/sifremi-unuttum">Yeni bağlantı iste</Link>
        </p>
      </section>
    )

  return (
    <section className="form-card">
      <h1>Yeni şifre belirle</h1>
      {done ? (
        <>
          <p className="alert alert-ok" role="status">
            {done}
          </p>
          <p>
            <Link className="btn btn-primary" to="/giris">
              Giriş yap
            </Link>
          </p>
        </>
      ) : (
        <form onSubmit={onSubmit} noValidate>
          <label htmlFor="password">Yeni şifre</label>
          <PasswordInput id="password" autoComplete="new-password" value={pw} onChange={setPw} />
          <p className="hint">En az 12 karakter; en az bir harf ve bir rakam.</p>
          <label htmlFor="password2">Yeni şifre (tekrar)</label>
          <PasswordInput id="password2" autoComplete="new-password" value={pw2} onChange={setPw2} />
          {error && (
            <p className="alert alert-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn-primary" disabled={sending}>
            {sending ? 'Kaydediliyor…' : 'Şifreyi kaydet'}
          </button>
          {error && (
            <p className="muted">
              <Link to="/sifremi-unuttum">Yeni bağlantı iste</Link>
            </p>
          )}
        </form>
      )}
    </section>
  )
}
