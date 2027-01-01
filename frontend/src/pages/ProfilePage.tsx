import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, apiPut } from '../api/client'
import { ROLE_LABELS } from '../auth/roles'
import ChangePasswordForm from '../components/ChangePasswordForm'
import type { Role } from '../api/client'

// Profilim (FR-08 hasta profili, FR-09 doktor profili, BR-26 "kendi profil: oku, güncelle").
// - Hasta: doğum tarihi, cinsiyet, boy, acil durum kişisi, T.C. kimlik no (isteğe bağlı).
//   Boy değişince BMI geçmiş kilo ölçümleri için yeni boyla hesaplanır (FR-21).
//   T.C. kimlik no şifreli saklanır (NFR-03); ekranda yalnızca son iki hanesi görünür.
// - Doktor: uzmanlık ve kurum. Ruhsat numarası değiştirilemez.

type Profile = {
  user_id: number
  email: string
  role: Role
  full_name: string
  phone: string | null
  birth_date: string | null
  gender: 'K' | 'E' | null
  height_cm: number | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  identity_no_masked: string | null
  kvkk_consent_at: string | null
  license_no: string | null
  specialty: string | null
  institution: string | null
}

export default function ProfilePage() {
  const [p, setP] = useState<Profile | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [birthDate, setBirthDate] = useState('')
  const [gender, setGender] = useState<'' | 'K' | 'E'>('')
  const [height, setHeight] = useState('')
  const [ecName, setEcName] = useState('')
  const [ecPhone, setEcPhone] = useState('')
  const [identity, setIdentity] = useState('')
  const [clearIdentity, setClearIdentity] = useState(false)
  const [specialty, setSpecialty] = useState('')
  const [institution, setInstitution] = useState('')

  function fill(d: Profile) {
    setP(d)
    setFullName(d.full_name)
    setPhone(d.phone ?? '')
    setBirthDate(d.birth_date ?? '')
    setGender(d.gender ?? '')
    setHeight(d.height_cm != null ? String(d.height_cm) : '')
    setEcName(d.emergency_contact_name ?? '')
    setEcPhone(d.emergency_contact_phone ?? '')
    setIdentity('')
    setClearIdentity(false)
    setSpecialty(d.specialty ?? '')
    setInstitution(d.institution ?? '')
  }

  useEffect(() => {
    apiGet<Profile>('/profile')
      .then(fill)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Profil yüklenemedi.'))
  }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!p) return
    setError(null)
    setNotice(null)
    const body: Record<string, unknown> = { full_name: fullName.trim(), phone: phone.trim() || null }
    if (p.role === 'HASTA') {
      const h = Number(height)
      if (!birthDate || !height) return setError('Doğum tarihi ve boy zorunludur.')
      if (!(h >= 100 && h <= 230)) return setError('Boy 100–230 cm arasında olmalıdır.')
      if (Boolean(ecName.trim()) !== Boolean(ecPhone.trim()))
        return setError('Acil durum kişisi için ad ve telefonun ikisi de girilmelidir.')
      if (identity.trim() && !/^\d{11}$/.test(identity.trim())) return setError('T.C. kimlik numarası 11 haneli olmalıdır.')
      Object.assign(body, {
        birth_date: birthDate,
        gender: gender || null,
        height_cm: h,
        emergency_contact_name: ecName.trim() || null,
        emergency_contact_phone: ecPhone.trim() || null,
        identity_no: identity.trim() || null,
        clear_identity_no: clearIdentity,
      })
    }
    if (p.role === 'DOKTOR') {
      if (!specialty.trim()) return setError('Uzmanlık alanı zorunludur.')
      Object.assign(body, { specialty: specialty.trim(), institution: institution.trim() || null })
    }
    setBusy(true)
    try {
      fill(await apiPut<Profile>('/profile', body))
      setNotice('Profiliniz kaydedildi.')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Profil kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  if (!p && !error) return <p>Yükleniyor…</p>
  if (!p)
    return (
      <p className="alert alert-error" role="alert">
        {error}
      </p>
    )

  return (
    <section>
      <h1>Profilim</h1>
      <form className="form-card" onSubmit={submit} noValidate>
        <p className="muted">
          {p.email} · {ROLE_LABELS[p.role]}
        </p>

        <label>
          Ad soyad
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} maxLength={120} required />
        </label>
        <label>
          Telefon (isteğe bağlı)
          <input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} />
        </label>

        {p.role === 'HASTA' && (
          <>
            <div className="radio-group">
              <label>
                Doğum tarihi
                <input type="date" value={birthDate} onChange={(e) => setBirthDate(e.target.value)} required />
              </label>
              <label>
                Boy (cm)
                <input type="number" min={100} max={230} step="0.1" value={height} onChange={(e) => setHeight(e.target.value)} required />
              </label>
            </div>
            <p className="hint">Boy, kilo ölçümlerinde vücut kitle indeksini (BMI) hesaplamak için kullanılır.</p>
            <label>
              Cinsiyet (isteğe bağlı)
              <select value={gender} onChange={(e) => setGender(e.target.value as '' | 'K' | 'E')}>
                <option value="">—</option>
                <option value="K">Kadın</option>
                <option value="E">Erkek</option>
              </select>
            </label>

            <fieldset>
              <legend>Acil durumda aranacak kişi</legend>
              <div className="radio-group">
                <label>
                  Ad soyad
                  <input value={ecName} onChange={(e) => setEcName(e.target.value)} maxLength={120} />
                </label>
                <label>
                  Telefon
                  <input type="tel" value={ecPhone} onChange={(e) => setEcPhone(e.target.value)} maxLength={20} />
                </label>
              </div>
            </fieldset>

            <fieldset>
              <legend>T.C. kimlik numarası (isteğe bağlı)</legend>
              <p className="hint" style={{ marginTop: 0 }}>
                Şifrelenerek saklanır; ekranda yalnızca son iki hanesi gösterilir.
              </p>
              {p.identity_no_masked && <p>Kayıtlı: {p.identity_no_masked}</p>}
              <label>
                {p.identity_no_masked ? 'Değiştirmek için yeni numara' : 'Numara'}
                <input
                  inputMode="numeric"
                  autoComplete="off"
                  value={identity}
                  onChange={(e) => setIdentity(e.target.value.replace(/\D/g, '').slice(0, 11))}
                  disabled={clearIdentity}
                />
              </label>
              {p.identity_no_masked && (
                <label className="checkbox">
                  <input type="checkbox" checked={clearIdentity} onChange={(e) => setClearIdentity(e.target.checked)} />
                  Kayıtlı numarayı sil
                </label>
              )}
            </fieldset>

            {p.kvkk_consent_at && (
              <p className="muted">
                KVKK aydınlatma metni onayı: {new Date(p.kvkk_consent_at + 'Z').toLocaleString('tr-TR')} ·{' '}
                <Link to="/kvkk-aydinlatma-metni">Metni oku</Link>
              </p>
            )}
          </>
        )}

        {p.role === 'DOKTOR' && (
          <>
            <label>
              Ruhsat numarası
              <input value={p.license_no ?? ''} readOnly aria-readonly="true" />
            </label>
            <p className="hint">Ruhsat numarası kayıtta doğrulandığı için değiştirilemez.</p>
            <label>
              Uzmanlık alanı
              <input value={specialty} onChange={(e) => setSpecialty(e.target.value)} maxLength={80} required />
            </label>
            <label>
              Kurum (isteğe bağlı)
              <input value={institution} onChange={(e) => setInstitution(e.target.value)} maxLength={120} />
            </label>
          </>
        )}

        {error && (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="alert alert-ok" role="status">
            {notice}
          </p>
        )}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          Kaydet
        </button>
      </form>
      <ChangePasswordForm />
    </section>
  )
}
