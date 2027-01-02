import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'

// CR-09: oturum kapanmadan 1 dakika önce ekranın altında çıkar.
// "Devam et" oturumu uzatır; bir şey yapılmazsa oturum kapanır ve giriş sayfası
// "Oturumunuz sona erdi" mesajıyla açılır (FR-05).
export default function SessionWarning() {
  const { user, expiresSoon, stayLoggedIn, logout } = useAuth()
  const [busy, setBusy] = useState(false)
  if (!user || !expiresSoon) return null

  return (
    <div className="session-warning alert alert-warn" role="alertdialog" aria-live="assertive" aria-labelledby="session-warning-text">
      <p id="session-warning-text">
        <strong>Oturumunuz 1 dakika içinde kapanacak.</strong> Devam etmek istiyor musunuz?
      </p>
      <div className="session-warning-actions">
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await stayLoggedIn()
            } finally {
              setBusy(false)
            }
          }}
        >
          Devam et
        </button>
        <button type="button" className="btn btn-light" onClick={logout}>
          Çıkış yap
        </button>
      </div>
    </div>
  )
}
