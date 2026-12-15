import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiPost } from '../api/client'

// FR-04: şifre sıfırlama bağlantısı isteme. Bağlantı 30 dakika geçerlidir.
// E-posta servisi sonraki aşamada; geliştirme ortamında backend bağlantıyı yanıtta da döner
// ve burada gösterilir (üretimde dönmez).

type Res = { message: string; dev_reset_link: string | null }

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [res, setRes] = useState<Res | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!email.trim()) {
      setError('E-posta adresinizi girin.')
      return
    }
    setSending(true)
    try {
      setRes(await apiPost<Res>('/auth/password-reset/request', { email: email.trim() }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İstek gönderilemedi.')
    } finally {
      setSending(false)
    }
  }

  const devPath = res?.dev_reset_link ? new URL(res.dev_reset_link).pathname + new URL(res.dev_reset_link).search : null

  return (
    <section className="form-card">
      <h1>Şifremi unuttum</h1>
      {!res && (
        <form onSubmit={onSubmit} noValidate>
          <label htmlFor="email">Kayıtlı e-posta adresiniz</label>
          <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          {error && (
            <p className="alert alert-error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="btn btn-primary" disabled={sending}>
            {sending ? 'Gönderiliyor…' : 'Sıfırlama bağlantısı gönder'}
          </button>
        </form>
      )}
      {res && (
        <>
          <p className="alert alert-ok" role="status">
            {res.message}
          </p>
          {devPath && (
            <div className="alert alert-warn">
              <p style={{ margin: 0 }}>
                Geliştirme ortamı: e-posta servisi henüz bağlı olmadığı için bağlantı burada gösteriliyor.
              </p>
              <p style={{ margin: '0.5rem 0 0' }}>
                <Link to={devPath}>Şifre sıfırlama sayfasını aç</Link>
              </p>
            </div>
          )}
        </>
      )}
      <p className="muted">
        <Link to="/giris">Giriş sayfasına dön</Link>
      </p>
    </section>
  )
}
