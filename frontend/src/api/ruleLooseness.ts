import type { AlertRule } from './client'

// Proje 3 (K5): hastaya özel eşik, aynı yön ve alandaki aktif sistem eşiğinden GEVŞEK mi?
// Kurala izin verilir (BR-17, doktorun klinik kararı); ekranda yalnızca uyarı gösterilir.
// Sunucudaki rules.is_looser ile aynı mantık.

type Params = { operator?: string; value?: number; field?: string }

function key(p: Params): string | null {
  const dir = p.operator === '>' || p.operator === '>=' ? 'high' : p.operator === '<' || p.operator === '<=' ? 'low' : null
  if (!dir || typeof p.value !== 'number' || Number.isNaN(p.value)) return null
  const field = !p.field || p.field === 'systolic' ? 'primary' : p.field
  return `${dir}:${field}`
}

export function isLooser(patient: Params, system: Params): boolean {
  const pk = key(patient)
  if (!pk || pk !== key(system)) return false
  const pv = patient.value as number
  const sv = system.value as number
  if (pk.startsWith('high')) return pv > sv || (pv === sv && patient.operator === '>' && system.operator === '>=')
  return pv < sv || (pv === sv && patient.operator === '<' && system.operator === '<=')
}

/** Formdaki eşiğin gevşettiği aktif sistem kuralı (yoksa undefined). */
export function loosenedSystemRule(rules: AlertRule[] | null, readingType: string, params: Params) {
  return (rules ?? []).find((r) => r.is_system && r.approval_status === 'ACTIVE' && r.rule_kind === 'THRESHOLD'
    && r.reading_type === readingType && isLooser(params, r.condition_params as Params))
}

export function describeThreshold(r: AlertRule) {
  const p = r.condition_params as Params
  return `${p.operator} ${p.value}`
}
