import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, apiGet, type PatientFileData } from '../api/client'
import { num, refText } from '../api/labFormat'
import { LastValues } from '../components/LastValues'
import AlertsPage from './AlertsPage'
import LabsPage from './LabsPage'
import ReadingsPage from './ReadingsPage'
import RulesPage from './RulesPage'

// Proje 3 (D1): Hasta dosyası. Doktor, bir hastanın her şeyini tek yerden görür:
// Özet · Ölçümler · Tahliller · Uyarılar · Bu hastanın sınırları.
// Önceden ölçüm, tahlil ve uyarılar ayrı sayfalarda, her seferinde hasta seçilerek açılıyordu.
// Yalnızca hastaya atanmış doktor açabilir (sunucu 403 döner ve erişim denemesini kaydeder).

type Tab = 'ozet' | 'olcumler' | 'tahliller' | 'uyarilar' | 'sinirlar'

const TABS: [Tab, string][] = [
  ['ozet', 'Özet'],
  ['olcumler', 'Ölçümler'],
  ['tahliller', 'Tahliller'],
  ['uyarilar', 'Uyarılar'],
  ['sinirlar', 'Bu hastanın sınırları'],
]

function date(d: string) {
  return new Date(d + 'T00:00:00').toLocaleDateString('tr-TR')
}

export default function PatientFilePage() {
  const { id } = useParams()
  const patientId = Number(id)
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find(([k]) => k === params.get('sekme'))?.[0] ?? 'ozet') as Tab
  const [data, setData] = useState<PatientFileData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setData(null)
    setError(null)
    apiGet<PatientFileData>(`/doctor/patients/${patientId}`)
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta dosyası yüklenemedi.'))
  }, [patientId, tab])

  if (error)
    return (
      <section>
        <p className="alert alert-error" role="alert">{error}</p>
        <Link to="/panel">← Hastalarım</Link>
      </section>
    )
  if (!data) return <p>Yükleniyor…</p>

  const counts: Partial<Record<Tab, number>> = {
    tahliller: data.labs_awaiting_comment,
    uyarilar: data.awaiting_review,
  }

  return (
    <section>
      <p><Link to="/panel">← Hastalarım</Link></p>
      <div className="dash-head">
        <h1>{data.full_name}</h1>
        {data.unwell_reported && <span className="unwell-flag">Hasta “kendimi kötü hissediyorum” dedi</span>}
      </div>
      <p className="muted">
        {data.age} yaş{data.gender ? ` · ${data.gender === 'K' ? 'Kadın' : data.gender === 'E' ? 'Erkek' : data.gender}` : ''}
        {' · '}{num(data.height_cm)} cm · {date(data.assigned_since)} tarihinden beri sizin hastanız
      </p>

      <div className="filter-row file-tabs" role="tablist" aria-label="Hasta dosyası">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            className={`btn btn-small ${tab === key ? 'btn-primary' : 'btn-light'}`}
            onClick={() => setParams(key === 'ozet' ? {} : { sekme: key })}>
            {label}
            {counts[key] ? <span className="nav-badge">{counts[key]}</span> : null}
          </button>
        ))}
      </div>

      {tab === 'ozet' && (
        <div className="file-summary">
          <article className={`card ${data.urgent_alerts > 0 ? 'card-urgent' : data.open_alerts > 0 ? 'card-warn' : ''}`}>
            <h2>Son değerler</h2>
            <LastValues values={data.last_values} />
            <p>
              {data.open_alerts === 0 ? (
                <span className="badge badge-ok">Açık uyarı yok</span>
              ) : (
                <button type="button" className="link-button" onClick={() => setParams({ sekme: 'uyarilar' })}>
                  <span className={`badge ${data.urgent_alerts > 0 ? 'badge-error' : 'badge-warn'}`}>
                    {data.open_alerts} açık uyarı{data.urgent_alerts > 0 ? ` · ${data.urgent_alerts} acil` : ''}
                  </span>
                  {data.awaiting_review > 0 && <span className="badge badge-status"> {data.awaiting_review} ele alınmayı bekliyor</span>}
                </button>
              )}
            </p>
          </article>

          <article className="card">
            <h2>İletişim</h2>
            <p>Hasta: {data.phone ? <a href={`tel:${data.phone}`}>{data.phone}</a> : <span className="muted">telefon yok</span>}</p>
            <p>
              Acil durumda aranacak:{' '}
              {data.emergency_contact_name || data.emergency_contact_phone ? (
                <>
                  {data.emergency_contact_name}{' '}
                  {data.emergency_contact_phone && <a href={`tel:${data.emergency_contact_phone}`}>{data.emergency_contact_phone}</a>}
                </>
              ) : (
                <span className="muted">girilmemiş</span>
              )}
            </p>
            <h3>Yakınlar / bakıcılar</h3>
            {data.caregivers.length === 0 ? (
              <p className="muted">Bağlı yakın yok.</p>
            ) : (
              <ul className="plain-list">
                {data.caregivers.map((c) => (
                  <li key={c.full_name}>
                    <strong>{c.full_name}</strong>
                    {c.phone && <> · <a href={`tel:${c.phone}`}>{c.phone}</a></>}
                    <br />
                    <span className="hint">
                      {[c.can_view_readings && 'ölçümleri görür', c.can_enter_readings && 'ölçüm girer',
                        c.can_view_labs && 'tahlilleri görür', c.can_receive_alerts && 'uyarı alır']
                        .filter(Boolean).join(' · ') || 'yetkisi yok'}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </article>

          <article className="card">
            <h2>Son tahliller</h2>
            {data.recent_labs.length === 0 ? (
              <p className="muted">Tahlil yok.</p>
            ) : (
              <ul className="plain-list">
                {data.recent_labs.map((l) => (
                  <li key={l.lab_id} className={l.out_of_range ? 'lv-flag' : ''}>
                    {l.test_name}: <strong>{num(l.result_value)}</strong> {l.unit}{' '}
                    <span className="hint">(ref. {refText(l)}) · {date(l.collected_at)}</span>
                    {l.out_of_range && <span className="badge badge-error"> referans dışı</span>}
                  </li>
                ))}
              </ul>
            )}
            {data.labs_awaiting_comment > 0 && (
              <button type="button" className="btn btn-light btn-small" onClick={() => setParams({ sekme: 'tahliller' })}>
                {data.labs_awaiting_comment} tahlil yorumunuzu bekliyor
              </button>
            )}
          </article>

          <article className="card">
            <h2>Bu hastanın sınırları</h2>
            <p>
              Bu hastaya özel <strong>{data.patient_rules_active}</strong> aktif kural var.
              Sistem eşikleri de bu hastaya uygulanır.
            </p>
            <button type="button" className="btn btn-light btn-small" onClick={() => setParams({ sekme: 'sinirlar' })}>
              Kuralları gör / düzenle
            </button>
          </article>
        </div>
      )}

      {tab === 'olcumler' && <ReadingsPage patientId={patientId} />}
      {tab === 'tahliller' && <LabsPage patientId={patientId} />}
      {tab === 'uyarilar' && <AlertsPage patientId={patientId} />}
      {tab === 'sinirlar' && <RulesPage patientId={patientId} />}
    </section>
  )
}
