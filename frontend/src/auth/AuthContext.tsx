// Oturum durumu: giriş yapan kullanıcı kim, rolü ne? (DC-05)
// Kullanım:  const { user, login, logout } = useAuth()
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import {
  SESSION_EXPIRED_EVENT,
  TOKEN_CHANGED_EVENT,
  apiGet,
  apiPost,
  getToken,
  setToken,
  tokenExpiry,
  type LoginResponse,
  type UserInfo,
} from '../api/client'

// FR-05: hareketsizlik süresi dolunca (doktor/yönetici 15, hasta/bakıcı 30 dk) oturum kapanır,
// kullanıcı giriş sayfasına yönlenir ve "oturumunuz sona erdi" mesajını görür.
const EXPIRED_FLAG = 'sessionExpired'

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

  // Süre dolunca veya backend 401 dönünce oturumu kapat.
  useEffect(() => {
    let timer: number | undefined
    const expire = () => {
      if (!getToken()) return
      try {
        sessionStorage.setItem(EXPIRED_FLAG, '1')
      } catch {
        /* yok say */
      }
      setToken(null)
      setUser(null)
    }
    const schedule = () => {
      window.clearTimeout(timer)
      const exp = tokenExpiry(getToken())
      if (exp != null) timer = window.setTimeout(expire, Math.max(0, exp - Date.now()) + 500)
    }
    schedule()
    window.addEventListener(TOKEN_CHANGED_EVENT, schedule)
    window.addEventListener(SESSION_EXPIRED_EVENT, expire)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener(TOKEN_CHANGED_EVENT, schedule)
      window.removeEventListener(SESSION_EXPIRED_EVENT, expire)
    }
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
