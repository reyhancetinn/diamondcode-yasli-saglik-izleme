// Giriş gerektiren sayfaları korur. İsteğe bağlı olarak yalnızca belirli rollere açar.
// Kullanım:
//   <Route path="/kurallar" element={<ProtectedRoute roles={['DOKTOR']}><RulesPage /></ProtectedRoute>} />
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import type { Role } from '../api/client'
import { useAuth } from './AuthContext'

export default function ProtectedRoute({ children, roles }: { children: ReactNode; roles?: Role[] }) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) return <p>Yükleniyor…</p>
  if (!user) return <Navigate to="/giris" replace state={{ from: location.pathname }} />
  if (roles && !roles.includes(user.role)) {
    return (
      <section>
        <h1>Yetkiniz yok</h1>
        <p className="muted">Bu sayfayı görüntüleme yetkiniz bulunmuyor.</p>
      </section>
    )
  }
  return <>{children}</>
}
