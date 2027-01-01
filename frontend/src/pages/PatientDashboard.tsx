import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError, apiGet,
  type AccessiblePatient, type Reading, type ReadingType,
} from '../api/client'
import { READING_LABELS, READING_ORDER } from '../api/readingTypes'
import ReadingsChart from '../components/ReadingsChart'
import PatientAlerts from '../components/PatientAlerts'
import QuickReadingEntry from '../components/QuickReadingEntry'

type Doctor = { full_name: string; specialty: string | null; institution: string | null }
type Contact = { emergency_contact_name: string | null; emergency_contact_phone: string | null }

function PatientContacts() {
  const [doctors, setDoctors] = useState<Doctor[] | null>(null)
  const [contact, setContact] = useState<Contact | null>(null)
  const [doctorError, setDoctorError] = useState(false)
  const [contactError, setContactError] = useState(false)

  useEffect(() => {
    apiGet<Doctor[]>('/patients/me/doctors').then(setDoctors).catch(() => setDoctorError(true))
    apiGet<Contact>('/profile').then(setContact).catch(() => setContactError(true))
  }, [])

  const name = contact?.emergency_contact_name?.trim()
  const phone = contact?.emergency_contact_phone?.replace(/[\s().-]/g, '') ?? ''
  const callable = /^\+?\d{7,15}$/.test(phone)

  return (
    <div className="card-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 20rem), 1fr))', overflowWrap: 'anywhere' }}>
      <section className="card" aria-labelledby="doctor-title">
        <h2 id="doctor-title">{doctors && doctors.length > 1 ? 'Doktorlarım' : 'Doktorum'}</h2>
        {doctorError ? <p role="alert">Doktor bilgisi yüklenemedi.</p> : !doctors ? <p>Yükleniyor…</p>
          : doctors.length === 0 ? <p>Henüz atanmış bir doktorunuz yok.</p>
          : doctors.map((d, i) => (
            <p key={i}>
              <strong>{d.full_name}</strong><br />
              {[d.specialty, d.institution].filter(Boolean).join(' · ')}
            </p>
          ))}
      </section>
      <section className="card" aria-labelledby="contact-title">
        <h2 id="contact-title">Acil durum kişim</h2>
        {contactError ? <p role="alert">Acil durum kişisi yüklenemedi.</p> : !contact ? <p>Yükleniyor…</p> : (
          <>
            {name && <p><strong>{name}</strong></p>}
            {!name && !phone && <p>Henüz acil durum kişisi eklemediniz.</p>}
            {(name || phone) && !callable && <p>Profilinize geçerli bir telefon numarası ekleyin.</p>}
            <div className="card-actions">
              {callable && <a className="btn btn-primary btn-big" href={'tel:' + phone}>Ara · {phone}</a>}
              <Link className="btn btn-light btn-big" to="/profil">{name || phone ? 'Düzenle' : 'Kişi ekle'}</Link>
            </div>
          </>
        )}
      </section>
    </div>
  )
}

export default function PatientDashboard() {
  // İ-5: hızlı girişte uyarı oluşunca "Açık uyarılar" bölümü yeniden yüklensin (key değişince yeniden kurulur).
  const [alertsKey, setAlertsKey] = useState(0)
  return (
    <section>
      <PatientAlerts key={alertsKey} />
      <PatientContacts />
      <PatientReadings onAlertsChanged={() => setAlertsKey((k) => k + 1)} />
    </section>
  )
}

function formatLatest(r: Reading) {
  const v = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))
  return r.reading_type === 'BP' && r.value_secondary !== null
    ? `${v(r.value_primary)} / ${v(r.value_secondary)}`
    : v(r.value_primary)
}

function PatientReadings({ onAlertsChanged }: { onAlertsChanged: () => void }) {
  const [patient, setPatient] = useState<AccessiblePatient | null>(null)
  const [readings, setReadings] = useState<Reading[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [type, setType] = useState<ReadingType>('GLUCOSE')

  // Hasta kendi kaydını /patients/accessible listesinden bulur (hastada tek kayıt döner).
  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((list) => {
        if (list.length === 0) throw new ApiError(404, 'Hasta profiliniz bulunamadı.')
        setPatient(list[0])
        return apiGet<Reading[]>(`/patients/${list[0].patient_id}/readings?days=7`)
      })
      .then(setReadings)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Ölçümler yüklenemedi.'))
  }, [])

  // İ-5: hızlı girişten sonra kartlar ve grafik yenilenir.
  function reload(alertsChanged: boolean) {
    if (alertsChanged) onAlertsChanged()
    if (!patient) return
    apiGet<Reading[]>(`/patients/${patient.patient_id}/readings?days=7`)
      .then(setReadings)
      .catch(() => { /* kayıt başarılı; liste bir sonraki açılışta yenilenir */ })
  }

  const active = useMemo(() => (readings ?? []).filter((r) => r.status === 'ACTIVE'), [readings])
  const latestByType = useMemo(() => {
    const map = new Map<ReadingType, Reading>()
    // Liste yeniden eskiye sıralı geliyor; ilk görülen en son ölçümdür.
    for (const r of active) if (!map.has(r.reading_type)) map.set(r.reading_type, r)
    return map
  }, [active])

  const selected = useMemo(() => active.filter((r) => r.reading_type === type), [active, type])
  if (error) return <p className="alert alert-error" role="alert">{error}</p>
  if (!patient || readings === null) return <p>Yükleniyor…</p>

  return (
    <section>
      <div className="dash-head">
        <h2>Son değerleriniz</h2>
      </div>
      {patient.can_enter_readings && (
        <p className="hint">Ölçüm girmek için ölçtüğünüz türün kartına dokunun; giriş kutusu kartların altında açılır.</p>
      )}

      <div className="stat-grid">
        {READING_ORDER.map((t) => {
          const r = latestByType.get(t)
          return (
            <button
              key={t}
              type="button"
              className={`stat-card stat-button ${type === t ? 'stat-selected' : ''}`}
              aria-pressed={type === t}
              onClick={() => setType(t)}
            >
              <span className="stat-label">{READING_LABELS[t]}</span>
              {r ? (
                <>
                  <strong className="stat-value">
                    {formatLatest(r)} <small>{r.unit}</small>
                  </strong>
                  <span className="hint">{new Date(r.measured_at + 'Z').toLocaleString('tr-TR')}</span>
                </>
              ) : (
                <span className="muted">Son 7 günde ölçüm yok</span>
              )}
            </button>
          )
        })}
      </div>

      {patient.can_enter_readings ? (
        <QuickReadingEntry patientId={patient.patient_id} type={type} onSaved={reload} />
      ) : (
        <p><Link className="btn btn-light btn-big" to="/olcumler">Ölçüm geçmişi</Link></p>
      )}

      <h2>Son 7 gün · {READING_LABELS[type]}</h2>
      <ReadingsChart
        readings={selected}
        days={7}
        unit={selected[0]?.unit ?? ''}
        isBp={type === 'BP'}
        label={READING_LABELS[type]}
      />
    </section>
  )
}
