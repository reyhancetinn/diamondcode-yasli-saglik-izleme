import { BrowserRouter, Link, Route, Routes, useNavigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { ROLE_LABELS } from './auth/roles'
import ProtectedRoute from './auth/ProtectedRoute'
import AlertBadge from './components/AlertBadge'
import AdminAssignmentsPage from './pages/AdminAssignmentsPage'
import AdminPendingUsersPage from './pages/AdminPendingUsersPage'
import AdminUsersPage from './pages/AdminUsersPage'
import AlertsPage from './pages/AlertsPage'
import CaregiversPage from './pages/CaregiversPage'
import DashboardPage from './pages/DashboardPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import HomePage from './pages/HomePage'
import KvkkPage from './pages/KvkkPage'
import LabsPage from './pages/LabsPage'
import LoginPage from './pages/LoginPage'
import MyDoctorPage from './pages/MyDoctorPage'
import PatientFilePage from './pages/PatientFilePage'
import ProfilePage from './pages/ProfilePage'
import ReadingsPage from './pages/ReadingsPage'
import RegisterPage from './pages/RegisterPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import RulesPage from './pages/RulesPage'

// Üst menü: giriş yapılmışsa role göre bağlantılar, değilse Giriş / Kayıt.
// Yeni sayfa ekleyenler buraya kendi bağlantılarını rol koşuluyla ekler.
function TopBar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  return (
    <header className="topbar">
      <strong>Akıllı Yaşlı Sağlığı İzleme</strong>
      <nav>
        <Link to="/">Ana sayfa</Link>
        {user ? (
          <>
            <Link to="/panel">Panelim</Link>
            {user.role !== 'YONETICI' && <Link to="/olcumler">Ölçümler</Link>}
            {user.role !== 'YONETICI' && <Link to="/laboratuvar">Laboratuvar</Link>}
            {user.role !== 'YONETICI' && (
              <Link to="/uyarilar">
                Uyarılar <AlertBadge />
              </Link>
            )}
            {(user.role === 'DOKTOR' || user.role === 'YONETICI') && <Link to="/kurallar">Kurallar</Link>}
            {user.role === 'HASTA' && <Link to="/doktorum">Doktorum</Link>}
            {user.role === 'HASTA' && <Link to="/bakicilarim">Bakıcılarım</Link>}
            {user.role === 'YONETICI' && <Link to="/yonetici/onay-bekleyenler">Onay bekleyenler</Link>}
            {user.role === 'YONETICI' && <Link to="/yonetici/doktor-atamalari">Doktor atamaları</Link>}
            {user.role === 'YONETICI' && <Link to="/yonetici/kullanicilar">Kullanıcılar</Link>}
            <Link to="/profil">Profilim</Link>
            <span className="topbar-user">
              {user.full_name} · {ROLE_LABELS[user.role]}
            </span>
            <button
              type="button"
              className="btn btn-light"
              onClick={() => {
                // Giriş sayfasında "Çıkış yaptınız." mesajı gösterilsin diye
                try {
                  sessionStorage.setItem('loggedOut', '1')
                } catch {
                  /* depolama kapalıysa mesaj gösterilmez */
                }
                logout()
                navigate('/giris')
              }}
            >
              Çıkış
            </button>
          </>
        ) : (
          <>
            <Link to="/giris">Giriş</Link>
            <Link to="/kayit">Kayıt ol</Link>
          </>
        )}
      </nav>
    </header>
  )
}

// Sayfa yönlendirmeleri burada. Yeni ekranlar (paneller vb.) buraya eklenir;
// giriş gerektirenler ProtectedRoute ile sarılır.
export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <TopBar />
        <main className="container">
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/giris" element={<LoginPage />} />
            <Route path="/kayit" element={<RegisterPage />} />
            <Route path="/kvkk-aydinlatma-metni" element={<KvkkPage />} />
            <Route path="/sifremi-unuttum" element={<ForgotPasswordPage />} />
            <Route path="/sifre-sifirla" element={<ResetPasswordPage />} />
            <Route
              path="/yonetici/kullanicilar"
              element={
                <ProtectedRoute roles={['YONETICI']}>
                  <AdminUsersPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/profil"
              element={
                <ProtectedRoute>
                  <ProfilePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/panel"
              element={
                <ProtectedRoute>
                  <DashboardPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/olcumler"
              element={
                <ProtectedRoute roles={['HASTA', 'DOKTOR', 'BAKICI']}>
                  <ReadingsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/laboratuvar"
              element={
                <ProtectedRoute roles={['HASTA', 'DOKTOR', 'BAKICI']}>
                  <LabsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/bakicilarim"
              element={
                <ProtectedRoute roles={['HASTA']}>
                  <CaregiversPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/doktorum"
              element={
                <ProtectedRoute roles={['HASTA']}>
                  <MyDoctorPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/hasta/:id"
              element={
                <ProtectedRoute roles={['DOKTOR']}>
                  <PatientFilePage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/uyarilar"
              element={
                <ProtectedRoute roles={['HASTA', 'DOKTOR', 'BAKICI']}>
                  <AlertsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/kurallar"
              element={
                <ProtectedRoute roles={['DOKTOR', 'YONETICI']}>
                  <RulesPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/yonetici/doktor-atamalari"
              element={
                <ProtectedRoute roles={['YONETICI']}>
                  <AdminAssignmentsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/yonetici/onay-bekleyenler"
              element={
                <ProtectedRoute roles={['YONETICI']}>
                  <AdminPendingUsersPage />
                </ProtectedRoute>
              }
            />
          </Routes>
        </main>
      </BrowserRouter>
    </AuthProvider>
  )
}
