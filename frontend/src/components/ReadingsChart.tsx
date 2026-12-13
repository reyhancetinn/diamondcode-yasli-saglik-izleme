import type { Reading } from '../api/client'

// Son N günün ölçümlerini çizgi grafikte gösterir (kütüphanesiz SVG).
// Tansiyonda iki çizgi vardır (büyük ve küçük tansiyon). İptal edilen (VOIDED) ölçümler çizilmez.

type Series = { name: string; color: string; points: { t: number; v: number }[] }

const W = 720
const H = 300
const PAD = { left: 64, right: 24, top: 20, bottom: 48 }
const DAY = 24 * 60 * 60 * 1000

function toMs(utcIso: string) {
  return new Date(utcIso + 'Z').getTime()
}

function buildSeries(readings: Reading[], isBp: boolean): Series[] {
  const active = readings.filter((r) => r.status === 'ACTIVE')
  const main: Series = {
    name: isBp ? 'Büyük tansiyon' : 'Değer',
    color: '#0b3d5c',
    points: active.map((r) => ({ t: toMs(r.measured_at), v: r.value_primary })),
  }
  if (!isBp) return [main]
  const small: Series = {
    name: 'Küçük tansiyon',
    color: '#b45f06',
    points: active
      .filter((r) => r.value_secondary !== null)
      .map((r) => ({ t: toMs(r.measured_at), v: r.value_secondary as number })),
  }
  return [main, small]
}

export default function ReadingsChart({
  readings,
  days = 7,
  unit,
  isBp = false,
  label,
}: {
  readings: Reading[]
  days?: number
  unit: string
  isBp?: boolean
  label: string
}) {
  const series = buildSeries(readings, isBp)
  const all = series.flatMap((s) => s.points)

  if (all.length === 0) {
    return <p className="alert alert-ok">Son {days} günde bu türde ölçüm yok.</p>
  }

  const end = Date.now()
  const start = end - days * DAY
  const vals = all.map((p) => p.v)
  let min = Math.min(...vals)
  let max = Math.max(...vals)
  if (min === max) {
    min -= 1
    max += 1
  }
  const span = max - min
  min -= span * 0.1
  max += span * 0.1

  const x = (t: number) => PAD.left + ((t - start) / (end - start)) * (W - PAD.left - PAD.right)
  const y = (v: number) => PAD.top + (1 - (v - min) / (max - min)) * (H - PAD.top - PAD.bottom)

  const yTicks = [0, 1, 2, 3].map((i) => min + ((max - min) * i) / 3)
  const xTicks = Array.from({ length: days + 1 }, (_, i) => start + i * DAY)
  const fmtVal = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1))

  const summary = `${label}: son ${days} günde ${all.length / series.length} ölçüm. En düşük ${fmtVal(
    Math.min(...vals),
  )}, en yüksek ${fmtVal(Math.max(...vals))} ${unit}.`

  return (
    <div className="chart-scroll">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label={summary}>
        <title>{summary}</title>
        {/* yatay kılavuz çizgileri ve değer etiketleri */}
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} stroke="#d0d9e0" />
            <text x={PAD.left - 8} y={y(v) + 5} textAnchor="end" fontSize="16" fill="#222">
              {fmtVal(v)}
            </text>
          </g>
        ))}
        {/* gün etiketleri */}
        {xTicks.map((t, i) => (
          <text key={t} x={x(t)} y={H - 16} textAnchor={i === 0 ? 'start' : i === xTicks.length - 1 ? 'end' : 'middle'} fontSize="15" fill="#222">
            {new Date(t).toLocaleDateString('tr-TR', { day: '2-digit', month: '2-digit' })}
          </text>
        ))}
        <text x={PAD.left - 8} y={14} textAnchor="end" fontSize="14" fill="#444">
          {unit}
        </text>
        {series.map((s) => {
          const pts = [...s.points].sort((a, b) => a.t - b.t)
          return (
            <g key={s.name}>
              {pts.length > 1 && (
                <polyline
                  fill="none"
                  stroke={s.color}
                  strokeWidth="3"
                  points={pts.map((p) => `${x(p.t)},${y(p.v)}`).join(' ')}
                />
              )}
              {pts.map((p) => (
                <circle key={p.t} cx={x(p.t)} cy={y(p.v)} r="6" fill={s.color} stroke="#fff" strokeWidth="2">
                  <title>
                    {s.name}: {fmtVal(p.v)} {unit} · {new Date(p.t).toLocaleString('tr-TR')}
                  </title>
                </circle>
              ))}
            </g>
          )
        })}
      </svg>
      {isBp && (
        <p className="chart-legend">
          <span className="legend-dot" style={{ background: '#0b3d5c' }} /> Büyük tansiyon{' '}
          <span className="legend-dot" style={{ background: '#b45f06' }} /> Küçük tansiyon
        </p>
      )}
    </div>
  )
}
