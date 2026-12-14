import { useAuth } from '../auth/AuthContext'
import { ROLE_LABELS } from '../auth/roles'
import AdminDashboardPage from './AdminDashboardPage'
import CaregiverPanelPage from './CaregiverPanelPage'
import DoctorDashboard from './DoctorDashboard'
import PatientDashboard from './PatientDashboard'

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
      {user.role === 'YONETICI' && <AdminDashboardPage />}
      {user.role === 'BAKICI' && <CaregiverPanelPage />}
      {user.role === 'HASTA' && <PatientDashboard />}
      {user.role === 'DOKTOR' && <DoctorDashboard />}
      <p className="disclaimer">Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.</p>
    </section>
  )
}
