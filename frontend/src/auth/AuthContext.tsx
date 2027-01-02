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
// CR-09: oturum kapanmadan bu kadar önce "1 dakika kaldı" uyarısı gösterilir.
const WARN_BEFORE_MS = 60_000

type AuthState = {
  user: UserInfo | null
  loading: boolean
  login: (email: string, password: string, rememberMe?: boolean) => Promise<UserInfo>
  logout: () => void
  /** CR-09: oturumun kapanmasına 1 dakikadan az kaldıysa true. */
  expiresSoon: boolean
  /** "Devam et": backend'e küçük bir istek atar; yanıttaki yeni belirteçle süre baştan başlar. */
  stayLoggedIn: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [expiresSoon, setExpiresSoon] = useState(false)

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
    let warnTimer: number | undefined
    const expire = () => {
      if (!getToken()) return
      try {
        sessionStorage.setItem(EXPIRED_FLAG, '1')
      } catch {
        /* yok say */
      }
      setToken(null)
      setUser(null)
      setExpiresSoon(false)
    }
    const schedule = () => {
      window.clearTimeout(timer)
      window.clearTimeout(warnTimer)
      setExpiresSoon(false)
      const exp = tokenExpiry(getToken())
      if (exp == null) return
      const left = exp - Date.now()
      timer = window.setTimeout(expire, Math.max(0, left) + 500)
      // "Beni hatırla" ile açılan uzun oturumlarda da aynı kural: son 1 dakikada uyar.
      if (left > WARN_BEFORE_MS) warnTimer = window.setTimeout(() => setExpiresSoon(true), left - WARN_BEFORE_MS)
      else if (left > 0) setExpiresSoon(true)
    }
    schedule()
    window.addEventListener(TOKEN_CHANGED_EVENT, schedule)
    window.addEventListener(SESSION_EXPIRED_EVENT, expire)
    return () => {
      window.clearTimeout(timer)
      window.clearTimeout(warnTimer)
      window.removeEventListener(TOKEN_CHANGED_EVENT, schedule)
      window.removeEventListener(SESSION_EXPIRED_EVENT, expire)
    }
  }, [])

  const login = useCallback(async (email: string, password: string, rememberMe = false) => {
    const data = await apiPost<LoginResponse>('/auth/login', { email, password, remember_me: rememberMe })
    setToken(data.access_token)
    setUser(data.user)
    return data.user
  }, [])

  const logout = useCallback(() => {
    setToken(null)
    setUser(null)
  }, [])

  const stayLoggedIn = useCallback(async () => {
    // Her başarılı istek yeni belirteç döndürür (kayan oturum); client onu saklar ve
    // TOKEN_CHANGED_EVENT ile sayaç baştan kurulur, uyarı kapanır.
    await apiGet<UserInfo>('/auth/me')
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, expiresSoon, stayLoggedIn }}>
      {children}
    </AuthContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth, AuthProvider içinde kullanılmalıdır.')
  return ctx
}
