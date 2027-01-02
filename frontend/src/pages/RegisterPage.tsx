import { useRef, useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { ApiError, apiPost, type RegisterRequest, type RegisterResponse } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import KvkkText from '../components/KvkkText'
import PasswordInput from '../components/PasswordInput'

type RequestedRole = RegisterRequest['role']

const ROLE_OPTIONS: { value: RequestedRole; label: string }[] = [
  { value: 'HASTA', label: 'Hasta' },
  { value: 'DOKTOR', label: 'Doktor' },
  { value: 'BAKICI', label: 'Bakıcı / hasta yakını' },
]

// Formda gösterilen hatalar backend'e gitmeden önce kontrol edilir; backend de aynı kuralları uygular.
function validate(f: FormState): string | null {
  if (f.full_name.trim().length < 2) return 'Ad soyad en az 2 karakter olmalıdır.'
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) return 'Geçerli bir e-posta adresi girin.'
  if (f.password.length < 12) return 'Şifre en az 12 karakter olmalıdır.'
  if (!/[A-Za-zÇĞİÖŞÜçğıöşü]/.test(f.password) || !/\d/.test(f.password))
    return 'Şifre en az bir harf ve bir rakam içermelidir.'
  if (f.password !== f.password2) return 'Şifreler birbiriyle eşleşmiyor.'
  if (f.role === 'HASTA') {
    if (!f.birth_date) return 'Doğum tarihi zorunludur.'
    const h = Number(f.height_cm)
    if (!f.height_cm || Number.isNaN(h) || h < 100 || h > 230) return 'Boy 100 ile 230 cm arasında olmalıdır.'
  }
  if (f.role === 'DOKTOR') {
    if (f.license_no.trim().length < 3) return 'Ruhsat numarası zorunludur.'
    if (f.specialty.trim().length < 2) return 'Uzmanlık alanı zorunludur.'
  }
  if (!f.kvkk_consent) return 'Devam etmek için KVKK aydınlatma metnini onaylamanız gerekir.'
  return null
}

type FormState = {
  full_name: string
  email: string
  password: string
  password2: string
  phone: string
  role: RequestedRole
  birth_date: string
  height_cm: string
  gender: '' | 'K' | 'E'
  license_no: string
  specialty: string
  institution: string
  kvkk_consent: boolean
}

const EMPTY: FormState = {
  full_name: '',
  email: '',
  password: '',
  password2: '',
  phone: '',
  role: 'HASTA',
  birth_date: '',
  height_cm: '',
  gender: '',
  license_no: '',
  specialty: '',
  institution: '',
  kvkk_consent: false,
}

export default function RegisterPage() {
  const { user } = useAuth()
  const [form, setForm] = useState<FormState>(EMPTY)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  // Form başarıdan sonra sıfırlandığı için kaydedilen rol ayrıca tutulur (doktor mu değil mi).
  const [registeredRole, setRegisteredRole] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  // KVKK aydınlatma metninin tamamı (FR-01, NFR-05): kayıt ekranından ayrılmadan pencerede okunur.
  const kvkkRef = useRef<HTMLDialogElement>(null)
  const [kvkkOpen, setKvkkOpen] = useState(false)

  if (user) return <Navigate to="/panel" replace />

  function openKvkk() {
    setKvkkOpen(true)
    kvkkRef.current?.showModal()
  }
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => setForm((f) => ({ ...f, [key]: value }))

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const problem = validate(form)
    if (problem) {
      setError(problem)
      return
    }

    const body: RegisterRequest = {
      full_name: form.full_name.trim(),
      email: form.email.trim(),
      password: form.password,
      phone: form.phone.trim() || undefined,
      role: form.role,
      kvkk_consent: form.kvkk_consent,
    }
    if (form.role === 'HASTA') {
      body.birth_date = form.birth_date
      body.height_cm = Number(form.height_cm)
      body.gender = form.gender || undefined
    }
    if (form.role === 'DOKTOR') {
      body.license_no = form.license_no.trim()
      body.specialty = form.specialty.trim()
      body.institution = form.institution.trim() || undefined
    }

    setSending(true)
    try {
      const res = await apiPost<RegisterResponse>('/auth/register', body)
      setRegisteredRole(form.role)
      setSuccess(res.message)
      setForm(EMPTY)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Kayıt yapılamadı.')
    } finally {
      setSending(false)
    }
  }

  if (success) {
    return (
      <section className="form-card">
        <h1>{registeredRole === 'DOKTOR' ? 'Kaydınız alındı' : 'Kaydınız tamamlandı'}</h1>
        <p className="alert alert-ok">{success}</p>
        <Link to="/giris" className="btn btn-primary">
          {registeredRole === 'DOKTOR' ? 'Giriş sayfasına dön' : 'Giriş yap'}
        </Link>
      </section>
    )
  }

  return (
    <section className="form-card">
      <h1>Kayıt ol</h1>
      <form onSubmit={onSubmit} noValidate>
        <fieldset>
          <legend>Hangi rolle kayıt oluyorsunuz?</legend>
          <div className="radio-group">
            {ROLE_OPTIONS.map((o) => (
              <label key={o.value} className="radio">
                <input
                  type="radio"
                  name="role"
                  value={o.value}
                  checked={form.role === o.value}
                  onChange={() => set('role', o.value)}
                />
                {o.label}
              </label>
            ))}
          </div>
          <p className="hint">Hasta ve yakın hesabı hemen açılır. Doktor hesabı, ruhsat kontrolünden sonra yönetici tarafından açılır.</p>
        </fieldset>

        <label htmlFor="full_name">Ad soyad</label>
        <input id="full_name" value={form.full_name} onChange={(e) => set('full_name', e.target.value)} />

        <label htmlFor="email">E-posta</label>
        <input id="email" type="email" autoComplete="email" value={form.email} onChange={(e) => set('email', e.target.value)} />

        <label htmlFor="phone">Telefon (isteğe bağlı)</label>
        <input id="phone" type="tel" value={form.phone} onChange={(e) => set('phone', e.target.value)} />

        <label htmlFor="password">Şifre</label>
        <PasswordInput id="password" autoComplete="new-password" value={form.password} onChange={(v) => set('password', v)} />
        <p className="hint">En az 12 karakter; en az bir harf ve bir rakam.</p>

        <label htmlFor="password2">Şifre (tekrar)</label>
        <PasswordInput id="password2" autoComplete="new-password" value={form.password2} onChange={(v) => set('password2', v)} />

        {form.role === 'HASTA' && (
          <>
            <label htmlFor="birth_date">Doğum tarihi</label>
            <input id="birth_date" type="date" value={form.birth_date} onChange={(e) => set('birth_date', e.target.value)} />

            <label htmlFor="height_cm">Boy (cm)</label>
            <input
              id="height_cm"
              type="number"
              min={100}
              max={230}
              value={form.height_cm}
              onChange={(e) => set('height_cm', e.target.value)}
            />

            <label htmlFor="gender">Cinsiyet (isteğe bağlı)</label>
            <select id="gender" value={form.gender} onChange={(e) => set('gender', e.target.value as FormState['gender'])}>
              <option value="">Belirtmek istemiyorum</option>
              <option value="K">Kadın</option>
              <option value="E">Erkek</option>
            </select>
          </>
        )}

        {form.role === 'DOKTOR' && (
          <>
            <label htmlFor="license_no">Ruhsat numarası</label>
            <input id="license_no" value={form.license_no} onChange={(e) => set('license_no', e.target.value)} />

            <label htmlFor="specialty">Uzmanlık alanı</label>
            <input id="specialty" value={form.specialty} onChange={(e) => set('specialty', e.target.value)} />

            <label htmlFor="institution">Kurum (isteğe bağlı)</label>
            <input id="institution" value={form.institution} onChange={(e) => set('institution', e.target.value)} />
          </>
        )}

        <div className="kvkk">
          <p>
            <strong>KVKK aydınlatma metni:</strong> Sağlık verileriniz 6698 sayılı Kişisel Verilerin Korunması
            Kanunu kapsamında yalnızca sağlık takibinizin yapılması amacıyla işlenir; yalnızca yetkilendirdiğiniz
            doktor ve bakıcılar tarafından görüntülenebilir.
          </p>
          <button type="button" className="btn btn-light btn-small" onClick={openKvkk}>
            Aydınlatma metninin tamamını oku
          </button>
          <label className="checkbox">
            <input type="checkbox" checked={form.kvkk_consent} onChange={(e) => set('kvkk_consent', e.target.checked)} />
            Aydınlatma metnini okudum; sağlık verilerimin bu metinde belirtilen amaçlarla işlenmesine açık rıza
            veriyorum.
          </label>
        </div>

        <dialog ref={kvkkRef} className="kvkk-dialog" aria-labelledby="kvkk-title" onClose={() => setKvkkOpen(false)}>
          <div className="kvkk-dialog-head">
            <h2 id="kvkk-title">KVKK Aydınlatma Metni</h2>
            <button type="button" className="btn btn-light btn-small" onClick={() => kvkkRef.current?.close()}>
              Kapat
            </button>
          </div>
          <div className="kvkk-dialog-body">{kvkkOpen && <KvkkText headingLevel={3} />}</div>
          <div className="kvkk-dialog-foot">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                set('kvkk_consent', true)
                kvkkRef.current?.close()
              }}
            >
              Okudum, onaylıyorum
            </button>
            <button type="button" className="btn btn-light" onClick={() => kvkkRef.current?.close()}>
              Kapat
            </button>
          </div>
        </dialog>

        {error && (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        )}

        <button type="submit" className="btn btn-primary" disabled={sending}>
          {sending ? 'Gönderiliyor…' : 'Kayıt ol'}
        </button>
      </form>
      <p className="muted">
        Zaten hesabınız var mı? <Link to="/giris">Giriş yapın</Link>
      </p>
    </section>
  )
}
