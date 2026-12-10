import { Link } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { ROLE_LABELS } from '../auth/roles'

// Giriş sonrası açılan geçici panel. Rol panelleri hazır oldukça buradan yönlendirilecek:
//   HASTA -> DC-17 hasta paneli · DOKTOR -> DC-15 doktor paneli · YONETICI -> DC-18 yönetici paneli
export default function DashboardPage() {
  const { user } = useAuth()
  if (!user) return null

  return (
    <section>
      <h1>Hoş geldiniz, {user.full_name}</h1>
      <p>
        Rolünüz: <span className="badge badge-ok">{ROLE_LABELS[user.role]}</span>
      </p>
      {user.role === 'YONETICI' && (
        <ul className="link-list">
          <li>
            <Link to="/yonetici/onay-bekleyenler">Onay bekleyen hesaplar →</Link>
          </li>
        </ul>
      )}
      <p className="muted">Rolünüze özel panel hazırlanıyor.</p>
      <p className="disclaimer">Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.</p>
    </section>
  )
}
