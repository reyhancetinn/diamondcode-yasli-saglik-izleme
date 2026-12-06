import { useEffect, useState } from 'react'
import { apiGet, type HealthResponse } from '../api/client'

// Geçici ana sayfa: backend ve veritabanı bağlantısını gösterir.
// Roller gelince (DC-03/DC-04) yerini rol bazlı panellere bırakacak.
export default function HomePage() {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    apiGet<HealthResponse>('/health')
      .then(setHealth)
      .catch(() => setError('Backend\'e ulaşılamadı. Sunucu çalışıyor mu?'))
  }, [])

  return (
    <section>
      <h1>Akıllı Yaşlı Sağlığı İzleme</h1>
      <p className="muted">Proje iskeleti çalışıyor. Sistem durumu:</p>

      {error && <p className="badge badge-error">{error}</p>}
      {!error && !health && <p>Kontrol ediliyor…</p>}
      {health && (
        <ul className="status-list">
          <li>
            API: <span className="badge badge-ok">{health.status}</span>
          </li>
          <li>
            Veritabanı:{' '}
            <span className={health.database === 'ok' ? 'badge badge-ok' : 'badge badge-error'}>
              {health.database === 'ok' ? 'bağlı' : 'ulaşılamıyor'}
            </span>
          </li>
        </ul>
      )}

      <p className="disclaimer">
        Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez.
      </p>
    </section>
  )
}
