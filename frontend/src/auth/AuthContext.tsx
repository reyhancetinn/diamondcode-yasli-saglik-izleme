// Oturum durumu: giriş yapan kullanıcı kim, rolü ne? (DC-05)
// Kullanım:  const { user, login, logout } = useAuth()
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { apiGet, apiPost, getToken, setToken, type LoginResponse, type UserInfo } from '../api/client'

type AuthState = {
  user: UserInfo | null
  loading: boolean
  login: (email: string, password: string) => Promise<UserInfo>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null)
  const [loading, setLoading] = useState(true)

  // Sayfa yenilenince kayıtlı token hâlâ geçerli mi diye bakılır.
  useEffect(() => {
    if (!getToken()) {
      setLoading(false)
      return
    }
    apiGet<UserInfo>('/auth/me')
      .then(setUser)
      .catch(() => setToken(null)) // süresi dolmuş veya geçersiz
      .finally(() => setLoading(false))
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const data = await apiPost<LoginResponse>('/auth/login', { email, password })
    setToken(data.access_token)
    setUser(data.user)
    return data.user
  }, [])

  const logout = useCallback(() => {
    setToken(null)
    setUser(null)
  }, [])

  return <AuthContext.Provider value={{ user, loading, login, logout }}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth, AuthProvider içinde kullanılmalıdır.')
  return ctx
}
