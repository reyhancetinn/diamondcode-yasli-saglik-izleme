import { BrowserRouter, Link, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { MENU } from './auth/menu'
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

// Üst menü: giriş yapılmışsa rolün menüsü (auth/menu.ts), değilse Giriş / Kayıt.
// Giriş yapmış kullanıcıya "Ana sayfa" gösterilmez (İ-11).
function TopBar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  return (
    <header className="topbar">
      <Link to={user ? '/panel' : '/'} className="topbar-brand">
        <strong>Akıllı Yaşlı Sağlığı İzleme</strong>
      </Link>
      <nav>
        {user ? (
          <>
            {MENU[user.role].map((item) => (
              <Link key={item.to} to={item.to}>
                {item.label}
                {item.badge && (
                  <>
                    {' '}
                    <AlertBadge />
                  </>
                )}
              </Link>
            ))}
            {user.role === 'HASTA' ? (
              <span className="topbar-user">
                {user.full_name} · {ROLE_LABELS[user.role]}
              </span>
            ) : (
              <Link to="/profil" className="topbar-user" title="Profilim">
                {user.full_name} · {ROLE_LABELS[user.role]}
              </Link>
            )}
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

// Giriş yapmış kullanıcı ana sayfa yerine kendi paneline gider (İ-11).
function HomeOrPanel() {
  const { user, loading } = useAuth()
  if (loading) return null
  return user ? <Navigate to="/panel" replace /> : <HomePage />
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
            <Route path="/" element={<HomeOrPanel />} />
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
