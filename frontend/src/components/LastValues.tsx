import type { LastValue } from '../api/client'
import { formatTime } from '../api/alertLabels'
import { READING_LABELS } from '../api/readingTypes'
import { num } from '../api/labFormat'

// Proje 3 (D2): hastanın her ölçüm türünün son değeri. Tek bir "son ölçüm" yanıltıcıydı
// (örn. son ölçüm kilo normal, ama şeker yüksek). Açık uyarısı olan tür kırmızı işaretlenir.

export function LastValues({ values }: { values: LastValue[] }) {
  if (values.length === 0) return <p className="muted">Son 90 günde ölçüm yok.</p>
  return (
    <ul className="last-values">
      {values.map((v) => (
        <li key={v.reading_type} className={v.flagged ? 'lv-flag' : ''}
          title={`${formatTime(v.measured_at)}${v.flagged ? ' · bu türde açık uyarı var' : ''}`}>
          <span className="lv-label">{READING_LABELS[v.reading_type]}</span>
          <strong>
            {num(v.value_primary)}{v.value_secondary !== null && `/${num(v.value_secondary)}`}
          </strong>{' '}
          <span className="lv-unit">{v.unit}</span>
          {v.flagged && <span className="lv-mark" aria-label="açık uyarı var"> !</span>}
        </li>
      ))}
    </ul>
  )
}
