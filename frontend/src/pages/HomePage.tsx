import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiGet, type HealthResponse } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import HeroIllustration from '../components/HeroIllustration'

// Karşılama sayfası. SRS'te ayrı bir ana sayfa istenmiyor; tasarım SRS 9. bölümdeki
// ilkelere uyar: büyük yazı, yüksek kontrast, tek ana görev, sade Türkçe (NFR-17…21).

const STEPS = [
  { title: 'Ölçüm girilir', text: 'Kan şekeri, tansiyon, nabız gibi değerler girilir.' },
  { title: 'Kural değerlendirir', text: 'Doktorun onayladığı kurallar ölçümü kontrol eder.' },
  { title: 'Uyarı oluşur', text: 'Riskli değerde uyarı açılır; hasta, doktor ve yakın kendi ekranında görür.' },
  { title: 'Doktor inceler', text: 'Doktor uyarıyı inceler ve notunu yazar.' },
]

type RoleKey = 'patient' | 'doctor' | 'caregiver'
const ROLES: { key: RoleKey; name: string; text: string }[] = [
  { key: 'patient', name: 'Hasta', text: 'Ölçümlerini girer ve grafikte takip eder.' },
  { key: 'doctor', name: 'Doktor', text: 'Hastalarını izler, uyarıları inceler.' },
  { key: 'caregiver', name: 'Bakıcı / hasta yakını', text: 'Hastanın izin verdiği bilgileri ve uyarıları görür.' },
]

function RoleIcon({ role }: { role: RoleKey }) {
  const common = { width: 40, height: 40, viewBox: '0 0 40 40', fill: 'none', stroke: 'currentColor', strokeWidth: 2.2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
  switch (role) {
    case 'patient':
      return (<svg {...common}><path d="M20 33s-11-6.6-11-15a6 6 0 0 1 11-3.3A6 6 0 0 1 31 18c0 8.4-11 15-11 15Z" /><path d="M13 20h4l2-4 3 7 2-3h3" /></svg>)
    case 'doctor':
      return (<svg {...common}><path d="M12 7v8a6 6 0 0 0 12 0V7" /><path d="M18 21v4a6 6 0 0 0 12 0v-3" /><circle cx="30" cy="19" r="3" /></svg>)
    case 'caregiver':
      return (<svg {...common}><circle cx="14" cy="12" r="4" /><circle cx="27" cy="14" r="3.2" /><path d="M6 32c0-5 3.6-9 8-9s8 4 8 9" /><path d="M22 32c0-4 2.2-7 5-7s5 3 5 7" /></svg>)
  }
}

export default function HomePage() {
  const { user } = useAuth()
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [down, setDown] = useState(false)

  useEffect(() => {
    apiGet<HealthResponse>('/health').then(setHealth).catch(() => setDown(true))
  }, [])

  const healthy = health?.status === 'ok' && health.database === 'ok'

  return (
    <div className="home">
      <section className="home-hero" aria-labelledby="home-title">
        <div className="home-hero-text">
          <h1 id="home-title">Sağlık ölçümleriniz tek yerde, riskli değerler doktorunuzun ekranında.</h1>
          <p className="home-lead">
            Evde aldığınız ölçümleri girin; riskli bir değerde uyarı açılır, doktorunuz ve izin verdiğiniz yakınınız
            kendi ekranında görür.
          </p>
          {user ? (
            <div className="home-actions">
              <Link className="btn btn-primary" to="/panel">Panelime git</Link>
            </div>
          ) : (
            <div className="home-actions">
              <Link className="btn btn-primary" to="/giris">Giriş yap</Link>
              <Link className="btn btn-outline" to="/kayit">Kayıt ol</Link>
            </div>
          )}
          {!user && (
            <p className="home-note">Hasta ve yakın hesabı hemen açılır; doktor hesabı yönetici onayından sonra kullanılır.</p>
          )}
        </div>
        <HeroIllustration />
      </section>

      <section className="home-section" aria-labelledby="how-title">
        <h2 id="how-title">Nasıl çalışır?</h2>
        <ol className="home-steps">
          {STEPS.map((s) => (
            <li key={s.title}>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="home-section" aria-labelledby="who-title">
        <h2 id="who-title">Kimler kullanır?</h2>
        <ul className="home-roles">
          {ROLES.map((r) => (
            <li key={r.key} className={`role-${r.key}`}>
              <span className="role-icon"><RoleIcon role={r.key} /></span>
              <div>
                <h3>{r.name}</h3>
                <p>{r.text}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <p className="disclaimer home-disclaimer">
        Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez. Acil bir durumda 112'yi arayın.
      </p>
      <p className="muted home-legal">
        <Link to="/kvkk-aydinlatma-metni">KVKK Aydınlatma Metni</Link>
      </p>

      {(down || (health && !healthy)) && (
        <p className="alert alert-error home-status" role="alert">
          {down
            ? 'Sisteme şu anda ulaşılamıyor. Lütfen daha sonra tekrar deneyin.'
            : 'Sistem şu anda kısmen çalışıyor (veritabanına ulaşılamıyor). Lütfen daha sonra tekrar deneyin.'}
        </p>
      )}
    </div>
  )
}
