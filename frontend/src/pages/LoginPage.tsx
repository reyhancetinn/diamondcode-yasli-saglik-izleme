import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import PasswordInput from '../components/PasswordInput'

function readFlag(key: string) {
  try {
    return sessionStorage.getItem(key) === '1'
  } catch {
    return false
  }
}

export default function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from ?? '/panel'
  // Çıkış sonrası veya oturum zaman aşımı (FR-05) sonrası gösterilecek bilgi
  const [loggedOut] = useState(() => readFlag('loggedOut'))
  const [expired] = useState(() => readFlag('sessionExpired'))
  useEffect(() => {
    try {
      sessionStorage.removeItem('loggedOut')
      sessionStorage.removeItem('sessionExpired')
    } catch {
      /* yok say */
    }
  }, [])

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  if (user) return <Navigate to="/panel" replace />

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!email.trim() || !password) {
      setError('E-posta ve şifre alanları zorunludur.')
      return
    }
    setSending(true)
    try {
      await login(email, password, rememberMe)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Giriş yapılamadı.')
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="form-card">
      <h1>Giriş</h1>
      {loggedOut && !error && (
        <p className="alert alert-ok" role="status">
          Çıkış yaptınız.
        </p>
      )}
      {expired && !loggedOut && !error && (
        <p className="alert alert-warn" role="status">
          Oturumunuz sona erdi. Lütfen tekrar giriş yapın.
        </p>
      )}
      <form onSubmit={onSubmit} noValidate>
        <label htmlFor="email">E-posta</label>
        <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />

        <label htmlFor="password">Şifre</label>
        <PasswordInput id="password" autoComplete="current-password" value={password} onChange={setPassword} />

        <label className="checkbox">
          <input type="checkbox" checked={rememberMe} onChange={(e) => setRememberMe(e.target.checked)} />
          <span>
            Beni hatırla
            <small className="muted"> (hasta ve yakın hesaplarında 30 gün; ortak kullanılan bilgisayarda işaretlemeyin)</small>
          </span>
        </label>

        {error && (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        )}

        <button type="submit" className="btn btn-primary" disabled={sending}>
          {sending ? 'Giriş yapılıyor…' : 'Giriş yap'}
        </button>
      </form>
      <p className="muted">
        <Link to="/sifremi-unuttum">Şifremi unuttum</Link>
      </p>
      <p className="muted">
        Hesabınız yok mu? <Link to="/kayit">Kayıt olun</Link>
      </p>
    </section>
  )
}
