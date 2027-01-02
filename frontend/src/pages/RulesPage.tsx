import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  ApiError, apiGet, apiPost,
  type AccessiblePatient, type AlertRule, type AlertSeverity, type ReadingType, type RuleApproval, type RuleKind,
  type RuleTemplate,
} from '../api/client'
import { RULE_STATUS_LABEL, SEVERITY_LABEL, formatTime } from '../api/alertLabels'
import { describeThreshold, loosenedSystemRule } from '../api/ruleLooseness'
import { READING_LABELS, READING_ORDER } from '../api/readingTypes'
import { useAuth } from '../auth/AuthContext'

// D4: Kural yönetimi ekranı (FR-27, BR-13). Yalnızca doktor.
// Yeni kural her zaman TASLAK açılır. Sıra: Taslak -> Klinik onay (kaynak zorunlu) -> Aktif.
// Yalnızca AKTİF kural uyarı üretir. Aşama kontrolü backend'dedir; ekran yalnızca
// o anda yapılabilecek işlemin butonunu gösterir.
// Sürümleme (FR-27, BR-16): aktif kural düzenlenmez; "Değiştir" yeni bir taslak sürüm açar.
// Yeni sürüm aktifleşince eski sürüm otomatik olarak kullanımdan kalkar.
// Yönetici (FR-27, BR-26 "O, devre dışı bırakma"): kuralları görür ve yalnızca devre dışı bırakır.
// Proje 3 (CR-10, D7, D8):
// - Genel kurallar sistem eşiğidir: doktor görür ama değiştiremez (düğme yok, backend 403).
// - Doktor yalnızca atandığı hastaya sınır yazar; hazır şablon yapıyı doldurur, değeri ve kaynağı doktor girer.
// - "Kaynakla onayla ve yayınla" tek adımdır; arka planda Taslak -> Klinik onay -> Aktif aynen kaydedilir.

const OPERATORS = ['>=', '>', '<=', '<'] as const
const OPERATOR_TEXT: Record<string, string> = { '>=': '≥', '>': '>', '<=': '≤', '<': '<' }
const FIELD_TEXT: Record<string, string> = { primary: '', systolic: 'büyük tansiyon ', diastolic: 'küçük tansiyon ' }
const DIRECTION_TEXT: Record<string, string> = { increasing: 'artış', decreasing: 'düşüş' }
const STATUS_FILTERS: (RuleApproval | 'ALL')[] = ['ALL', 'DRAFT', 'CLINICALLY_VALIDATED', 'ACTIVE', 'RETIRED']

function describe(rule: AlertRule): string {
  const p = rule.condition_params as Record<string, string | number>
  const field = FIELD_TEXT[String(p.field ?? 'primary')] ?? ''
  if (rule.rule_kind === 'THRESHOLD') {
    return `${READING_LABELS[rule.reading_type]} ${field}${OPERATOR_TEXT[String(p.operator)] ?? p.operator} ${p.value}`
  }
  return `${READING_LABELS[rule.reading_type]} ${field}art arda ${p.n} ölçümde ${DIRECTION_TEXT[String(p.direction)] ?? p.direction}`
}

// Proje 3 (D1): hasta dosyasında "Bu hastanın sınırları" sekmesi olarak `patientId` ile açılır;
// o hastaya özel kurallar ve herkese uygulanan genel kurallar gösterilir, yeni kural o hastaya yazılır.
export default function RulesPage({ patientId: fixedPatientId }: { patientId?: number } = {}) {
  const { user } = useAuth()
  const isAdmin = user?.role === 'YONETICI'
  const [rules, setRules] = useState<AlertRule[] | null>(null)
  const [patients, setPatients] = useState<AccessiblePatient[]>([])
  const [statusFilter, setStatusFilter] = useState<RuleApproval | 'ALL'>('ALL')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)

  // klinik onay formu
  const [validatingId, setValidatingId] = useState<number | null>(null)
  const [source, setSource] = useState('')
  const [sourceError, setSourceError] = useState<string | null>(null)

  // yeni sürüm formu
  const [versioningId, setVersioningId] = useState<number | null>(null)
  const [vOperator, setVOperator] = useState('>=')
  const [vValue, setVValue] = useState('')
  const [vN, setVN] = useState('3')
  const [vDirection, setVDirection] = useState('increasing')
  const [vSeverity, setVSeverity] = useState<AlertSeverity>('WARNING')
  const [vError, setVError] = useState<string | null>(null)

  function openVersion(rule: AlertRule) {
    const p = rule.condition_params as Record<string, string | number>
    setVersioningId(rule.rule_id)
    setValidatingId(null)
    setVOperator(String(p.operator ?? '>='))
    setVValue(p.value != null ? String(p.value) : '')
    setVN(p.n != null ? String(p.n) : '3')
    setVDirection(String(p.direction ?? 'increasing'))
    setVSeverity(rule.severity)
    setVError(null)
  }

  async function submitVersion(e: FormEvent, rule: AlertRule) {
    e.preventDefault()
    const old = rule.condition_params as Record<string, unknown>
    let params: Record<string, unknown>
    if (rule.rule_kind === 'THRESHOLD') {
      const v = Number(vValue.replace(',', '.'))
      if (!vValue.trim() || Number.isNaN(v)) return setVError('Eşik değeri sayı olmalıdır.')
      params = { operator: vOperator, value: v }
    } else {
      const k = Number(vN)
      if (!Number.isInteger(k) || k < 2 || k > 10) return setVError('Ölçüm sayısı 2 ile 10 arasında olmalıdır.')
      params = { n: k, direction: vDirection }
    }
    if (old.field) params.field = old.field
    setBusyId(rule.rule_id)
    setError(null)
    setNotice(null)
    try {
      const created = await apiPost<AlertRule>(`/rules/${rule.rule_id}/versions`, {
        condition_params: params,
        severity: vSeverity,
      })
      setVersioningId(null)
      setNotice(
        `Sürüm ${created.version} taslak olarak oluşturuldu. Klinik onay verip aktifleştirdiğinizde eski sürüm kullanımdan kalkar.`,
      )
      load()
    } catch (err) {
      setVError(err instanceof ApiError ? err.message : 'Yeni sürüm oluşturulamadı.')
    } finally {
      setBusyId(null)
    }
  }

  // yeni kural formu
  const [showForm, setShowForm] = useState(false)
  const [name, setName] = useState('')
  const [readingType, setReadingType] = useState<ReadingType>('GLUCOSE')
  const [kind, setKind] = useState<RuleKind>('THRESHOLD')
  const [operator, setOperator] = useState<string>('>=')
  const [value, setValue] = useState('')
  const [field, setField] = useState('primary')
  const [n, setN] = useState('3')
  const [direction, setDirection] = useState('increasing')
  const [severity, setSeverity] = useState<AlertSeverity>('WARNING')
  const [patientId, setPatientId] = useState(fixedPatientId ? String(fixedPatientId) : '')
  const [formErrors, setFormErrors] = useState<Record<string, string>>({})
  const [templates, setTemplates] = useState<RuleTemplate[]>([])
  const [templateHint, setTemplateHint] = useState<string | null>(null)
  const [publishNow, setPublishNow] = useState(true)
  const [newSource, setNewSource] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(() => {
    setError(null)
    const q = statusFilter === 'ALL' ? '' : `?approval_status=${statusFilter}`
    apiGet<AlertRule[]>(`/rules${q}`)
      .then((list) => setRules(fixedPatientId
        ? list.filter((r) => r.patient_id === fixedPatientId || r.patient_id === null)
        : list))
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Kurallar yüklenemedi.'))
  }, [statusFilter, fixedPatientId])

  useEffect(load, [load])
  useEffect(() => {
    apiGet<AccessiblePatient[]>('/patients/accessible')
      .then((list) => {
        setPatients(list)
        // Proje 3: genel kural yazılamaz; form her zaman bir hasta için açılır.
        if (!fixedPatientId && list[0]) setPatientId((cur) => cur || String(list[0].patient_id))
      })
      .catch(() => setPatients([]))
    if (!isAdmin) apiGet<RuleTemplate[]>('/rules/templates').then(setTemplates).catch(() => setTemplates([]))
  }, [fixedPatientId, isAdmin])

  function applyTemplate(t: RuleTemplate) {
    setName(t.title)
    setReadingType(t.reading_type)
    setKind(t.rule_kind)
    if (t.operator) setOperator(t.operator)
    setField(t.field && t.field !== 'primary' ? t.field : 'primary')
    if (t.n) setN(String(t.n))
    if (t.direction) setDirection(t.direction)
    setSeverity(t.severity)
    setValue('')
    setTemplateHint(t.hint)
    setFormErrors({})
  }

  function patientName(id: number | null) {
    if (id == null) return 'Tüm hastalar (sistem eşiği)'
    return patients.find((p) => p.patient_id === id)?.full_name ?? `Hasta #${id}`
  }

  function replaceRule(updated: AlertRule) {
    setRules((list) => {
      const next = (list ?? []).map((r) => (r.rule_id === updated.rule_id ? updated : r))
      return statusFilter === 'ALL' ? next : next.filter((r) => r.approval_status === statusFilter)
    })
  }

  async function change(rule: AlertRule, action: 'validate' | 'activate' | 'retire', body?: unknown) {
    if (action === 'retire' && !window.confirm(`"${rule.name}" kuralı kullanımdan kaldırılsın mı? Bu kural artık uyarı üretmez.`)) return
    setBusyId(rule.rule_id)
    setError(null)
    setNotice(null)
    try {
      const updated = await apiPost<AlertRule>(`/rules/${rule.rule_id}/${action}`, body)
      // Aktifleştirme eski sürümü de değiştirebilir (RETIRED); listeyi yeniden yükle.
      if (action === 'activate') load()
      else replaceRule(updated)
      setNotice(
        action === 'validate'
          ? 'Kural klinik olarak onaylandı. Uyarı üretmesi için “Aktifleştir” butonuna basın.'
          : action === 'activate'
            ? 'Kural aktif. Bundan sonraki ölçümler bu kurala göre değerlendirilecek.'
            : 'Kural kullanımdan kaldırıldı.',
      )
      setValidatingId(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  function submitValidate(e: FormEvent, rule: AlertRule) {
    e.preventDefault()
    if (source.trim().length < 3) {
      setSourceError('Kaynak bilgisi zorunludur (en az 3 karakter).')
      return
    }
    // Proje 3: "Kaynakla onayla ve yayınla" (tek adım; arka planda onay + aktifleştirme)
    publish(rule, source.trim())
  }

  async function publish(rule: AlertRule, src: string) {
    setBusyId(rule.rule_id)
    setError(null)
    setNotice(null)
    try {
      await apiPost<AlertRule>(`/rules/${rule.rule_id}/publish`, { source_reference: src })
      load()
      setNotice('Kural onaylandı ve yayında. Bundan sonraki ölçümler bu kurala göre değerlendirilecek.')
      setValidatingId(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Kural yayınlanamadı.')
    } finally {
      setBusyId(null)
    }
  }

  async function submitCreate(e: FormEvent) {
    e.preventDefault()
    const errs: Record<string, string> = {}
    if (name.trim().length < 3) errs.name = 'Kural adı en az 3 karakter olmalıdır.'
    let params: Record<string, unknown>
    if (kind === 'THRESHOLD') {
      const v = Number(value.replace(',', '.'))
      if (value.trim() === '' || !Number.isFinite(v)) errs.value = 'Eşik değeri bir sayı olmalıdır.'
      params = { operator, value: v }
    } else {
      const k = Number(n)
      if (!Number.isInteger(k) || k < 2 || k > 10) errs.n = 'Ölçüm sayısı 2 ile 10 arasında olmalıdır.'
      params = { n: k, direction }
    }
    if (readingType === 'BP' && field !== 'primary') params.field = field
    if (!patientId) errs.patient = 'Kuralın uygulanacağı hastayı seçin.'
    if (publishNow && newSource.trim().length < 3) errs.source = 'Yayınlamak için klinik kaynak zorunludur (en az 3 karakter).'
    setFormErrors(errs)
    if (Object.keys(errs).length > 0) return

    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const created = await apiPost<AlertRule>('/rules', {
        name: name.trim(),
        reading_type: readingType,
        rule_kind: kind,
        condition_params: params,
        severity,
        patient_id: Number(patientId),
        publish_source_reference: publishNow ? newSource.trim() : null,
      })
      setNotice(created.approval_status === 'ACTIVE'
        ? `"${created.name}" onaylandı ve yayında.`
        : `"${created.name}" taslak olarak kaydedildi. Uyarı üretmesi için “Kaynakla onayla ve yayınla”ya basın.`)
      setShowForm(false)
      setName('')
      setValue('')
      setNewSource('')
      setTemplateHint(null)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Kural kaydedilemedi.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section>
      <div className="dash-head">
        {fixedPatientId ? <h2>Bu hastaya uygulanan kurallar</h2> : <h1>Uyarı kuralları</h1>}
        {!showForm && !isAdmin && (
          <button type="button" className="btn btn-primary" onClick={() => { setShowForm(true); setFormErrors({}) }}>
            + Yeni kural
          </button>
        )}
      </div>
      <p className="muted">
        <strong>Sistem eşikleri</strong> herkese uygulanır ve değiştirilemez. Hastanıza özel sınırı kaynağıyla
        yazıp tek adımda yayınlayabilirsiniz (arka planda Taslak → Klinik onay → Aktif kaydedilir).
        Yalnızca aktif kurallar uyarı üretir.
        {isAdmin && ' Yönetici olarak kuralları görebilir ve gerekirse devre dışı bırakabilirsiniz; kural yazma ve onaylama doktordadır.'}
      </p>

      {showForm && (
        <form className="form-card rule-form card" onSubmit={submitCreate} noValidate>
          <h2>Yeni hasta sınırı</h2>
          {templates.length > 0 && (
            <>
              <p className="hint">Hazır şablondan başlayın (değeri ve kaynağı siz girersiniz):</p>
              <div className="template-chips">
                {templates.map((t) => (
                  <button key={t.key} type="button" className="btn btn-light btn-small" onClick={() => applyTemplate(t)}>
                    {t.title}
                  </button>
                ))}
              </div>
              {templateHint && <p className="alert alert-ok">{templateHint}</p>}
            </>
          )}
          <label htmlFor="rule-name">Kural adı</label>
          <input id="rule-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)}
            placeholder="Kan şekeri çok yüksek" aria-invalid={!!formErrors.name} />
          {formErrors.name && <p className="field-error">{formErrors.name}</p>}

          <label htmlFor="rule-type">Ölçüm türü</label>
          <select id="rule-type" value={readingType} onChange={(e) => { setReadingType(e.target.value as ReadingType); setField('primary') }}>
            {READING_ORDER.map((t) => <option key={t} value={t}>{READING_LABELS[t]}</option>)}
          </select>

          {readingType === 'BP' && (
            <>
              <label htmlFor="rule-field">Tansiyonun hangi değeri?</label>
              <select id="rule-field" value={field} onChange={(e) => setField(e.target.value)}>
                <option value="primary">Büyük tansiyon (sistolik)</option>
                <option value="diastolic">Küçük tansiyon (diyastolik)</option>
              </select>
            </>
          )}

          <fieldset>
            <legend>Kural türü</legend>
            <div className="radio-group">
              <label className="radio">
                <input type="radio" name="kind" checked={kind === 'THRESHOLD'} onChange={() => setKind('THRESHOLD')} />
                Eşik (tek ölçüm)
              </label>
              <label className="radio">
                <input type="radio" name="kind" checked={kind === 'TREND'} onChange={() => setKind('TREND')} />
                Trend (art arda ölçümler)
              </label>
            </div>
          </fieldset>

          {kind === 'THRESHOLD' ? (
            <div className="inline-fields">
              <div>
                <label htmlFor="rule-op">Koşul</label>
                <select id="rule-op" value={operator} onChange={(e) => setOperator(e.target.value)}>
                  {OPERATORS.map((o) => <option key={o} value={o}>{OPERATOR_TEXT[o]}</option>)}
                </select>
              </div>
              <div>
                <label htmlFor="rule-value">Eşik değeri</label>
                <input id="rule-value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)}
                  placeholder="250" aria-invalid={!!formErrors.value} />
              </div>
            </div>
          ) : (
            <div className="inline-fields">
              <div>
                <label htmlFor="rule-n">Kaç ölçüm?</label>
                <input id="rule-n" type="number" min={2} max={10} value={n} onChange={(e) => setN(e.target.value)}
                  aria-invalid={!!formErrors.n} />
              </div>
              <div>
                <label htmlFor="rule-dir">Yön</label>
                <select id="rule-dir" value={direction} onChange={(e) => setDirection(e.target.value)}>
                  <option value="increasing">Sürekli artış</option>
                  <option value="decreasing">Sürekli düşüş</option>
                </select>
              </div>
            </div>
          )}
          {formErrors.value && <p className="field-error">{formErrors.value}</p>}
          {kind === 'THRESHOLD' && (() => {
            // Proje 3 (K5): izin verilir ama doktor bilerek yazsın
            const sys = loosenedSystemRule(rules, readingType, {
              operator, value: Number(value.replace(',', '.')), field: readingType === 'BP' ? field : undefined,
            })
            return sys && value.trim() !== '' ? (
              <p className="alert alert-warn" role="status">
                Bu sınır sistem eşiğinden ({describeThreshold(sys)}) daha gevşek. Yayınlanırsa bu hasta için
                “{sys.name}” çalışmaz; uyarı ancak sizin sınırınız aşılınca gelir.
              </p>
            ) : null
          })()}
          {formErrors.n && <p className="field-error">{formErrors.n}</p>}

          <label htmlFor="rule-sev">Önem</label>
          <select id="rule-sev" value={severity} onChange={(e) => setSeverity(e.target.value as AlertSeverity)}>
            <option value="INFO">{SEVERITY_LABEL.INFO}</option>
            <option value="WARNING">{SEVERITY_LABEL.WARNING}</option>
            <option value="URGENT">{SEVERITY_LABEL.URGENT}</option>
          </select>

          {!fixedPatientId && (
            <>
              <label htmlFor="rule-patient">Hangi hasta için?</label>
              <select id="rule-patient" value={patientId} onChange={(e) => setPatientId(e.target.value)}
                aria-invalid={!!formErrors.patient}>
                {patients.map((p) => <option key={p.patient_id} value={p.patient_id}>{p.full_name}</option>)}
              </select>
              {formErrors.patient && <p className="field-error">{formErrors.patient}</p>}
              <p className="hint">Genel eşikler sistem kuralıdır; siz yalnızca atandığınız hastaya sınır yazarsınız.</p>
            </>
          )}

          <label className="radio">
            <input type="checkbox" checked={publishNow} onChange={(e) => setPublishNow(e.target.checked)} />
            Kaynakla onayla ve hemen yayınla
          </label>
          {publishNow && (
            <>
              <label htmlFor="rule-src">Klinik kaynak (zorunlu)</label>
              <input id="rule-src" value={newSource} maxLength={300} onChange={(e) => setNewSource(e.target.value)}
                placeholder="Örn. hekim değerlendirmesi, 01.01.2027" aria-invalid={!!formErrors.source} />
              {formErrors.source && <p className="field-error">{formErrors.source}</p>}
            </>
          )}

          <div className="card-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {publishNow ? 'Kaydet ve yayınla' : 'Taslak olarak kaydet'}
            </button>
            <button type="button" className="btn btn-light" onClick={() => setShowForm(false)}>Vazgeç</button>
          </div>
        </form>
      )}

      <div className="filter-row" role="group" aria-label="Kural durumu filtresi">
        {STATUS_FILTERS.map((s) => (
          <button key={s} type="button" className={`btn btn-small ${statusFilter === s ? 'btn-primary' : 'btn-light'}`}
            aria-pressed={statusFilter === s} onClick={() => setStatusFilter(s)}>
            {s === 'ALL' ? 'Tümü' : RULE_STATUS_LABEL[s]}
          </button>
        ))}
      </div>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {rules === null && !error && <p>Yükleniyor…</p>}
      {rules && rules.length === 0 && <p className="alert alert-ok">Bu durumda kural yok.</p>}

      <div className="card-grid">
        {rules?.map((r) => (
          <article key={r.rule_id} className={`card rule-card rule-${r.approval_status.toLowerCase()}`}>
            <div className="alert-top">
              <span className={`badge rule-badge-${r.approval_status.toLowerCase()}`}>{RULE_STATUS_LABEL[r.approval_status]}</span>
              <span className={`badge sev-badge-${r.severity.toLowerCase()}`}>{SEVERITY_LABEL[r.severity]}</span>
              {r.is_system && <span className="badge badge-status">Sistem eşiği</span>}
              {r.loosens_system_rule_id && (
                <span className="badge badge-warn" title="Bu hasta için aynı yöndeki sistem eşiği çalışmaz">
                  Sistem eşiğinden gevşek
                </span>
              )}
            </div>
            <h3>
              {r.name} <span className="hint">· Sürüm {r.version}</span>
            </h3>
            <p className="rule-condition">{describe(r)}</p>
            <p className="hint">{patientName(r.patient_id)}</p>
            <p className="hint">Yazan: {r.created_by_name} · {formatTime(r.created_at)}</p>
            {r.approved_by_name && (
              <p className="hint">Onaylayan: {r.approved_by_name} · {formatTime(r.approved_at)}<br />Kaynak: {r.source_reference}</p>
            )}

            {versioningId === r.rule_id ? (
              <form className="close-form" onSubmit={(e) => submitVersion(e, r)} noValidate>
                <p className="hint" style={{ marginTop: 0 }}>
                  Yeni sürüm (sürüm {r.version + 1}) taslak olarak açılır; onaylanana kadar bu sürüm çalışmaya devam eder.
                </p>
                {r.rule_kind === 'THRESHOLD' ? (
                  <div className="radio-group">
                    <label>
                      Koşul
                      <select value={vOperator} onChange={(e) => setVOperator(e.target.value)}>
                        {OPERATORS.map((o) => (
                          <option key={o} value={o}>
                            {OPERATOR_TEXT[o]}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Eşik değeri
                      <input inputMode="decimal" value={vValue} onChange={(e) => setVValue(e.target.value)} />
                    </label>
                  </div>
                ) : (
                  <div className="radio-group">
                    <label>
                      Art arda ölçüm sayısı
                      <input type="number" min={2} max={10} value={vN} onChange={(e) => setVN(e.target.value)} />
                    </label>
                    <label>
                      Yön
                      <select value={vDirection} onChange={(e) => setVDirection(e.target.value)}>
                        <option value="increasing">Artış</option>
                        <option value="decreasing">Düşüş</option>
                      </select>
                    </label>
                  </div>
                )}
                <label>
                  Önem derecesi
                  <select value={vSeverity} onChange={(e) => setVSeverity(e.target.value as AlertSeverity)}>
                    {(['INFO', 'WARNING', 'URGENT'] as const).map((sv) => (
                      <option key={sv} value={sv}>
                        {SEVERITY_LABEL[sv]}
                      </option>
                    ))}
                  </select>
                </label>
                {vError && <p className="field-error">{vError}</p>}
                <div className="card-actions">
                  <button type="submit" className="btn btn-primary btn-small" disabled={busyId === r.rule_id}>
                    Yeni sürümü oluştur
                  </button>
                  <button type="button" className="btn btn-light btn-small" onClick={() => setVersioningId(null)}>
                    Vazgeç
                  </button>
                </div>
              </form>
            ) : validatingId === r.rule_id ? (
              <form className="close-form" onSubmit={(e) => submitValidate(e, r)} noValidate>
                <label htmlFor={`src-${r.rule_id}`}>Klinik kaynak (zorunlu)</label>
                <input id={`src-${r.rule_id}`} value={source} maxLength={300}
                  placeholder="ADA 2025 hiperglisemi önerisi" aria-invalid={sourceError !== null}
                  onChange={(e) => { setSource(e.target.value); setSourceError(null) }} />
                {sourceError && <p className="field-error">{sourceError}</p>}
                <div className="card-actions">
                  <button type="submit" className="btn btn-primary btn-small" disabled={busyId === r.rule_id}>Onayla ve yayınla</button>
                  <button type="button" className="btn btn-light btn-small" onClick={() => setValidatingId(null)}>Vazgeç</button>
                </div>
              </form>
            ) : r.is_system && !isAdmin ? (
              <p className="hint">Sistem eşiği · tüm hastalara uygulanır, doktorlar değiştiremez.</p>
            ) : (
              <div className="card-actions">
                {!isAdmin && r.approval_status === 'DRAFT' && (
                  <button type="button" className="btn btn-primary btn-small" disabled={busyId === r.rule_id}
                    onClick={() => { setValidatingId(r.rule_id); setSource(''); setSourceError(null) }}>
                    Kaynakla onayla ve yayınla
                  </button>
                )}
                {!isAdmin && r.approval_status === 'CLINICALLY_VALIDATED' && (
                  <button type="button" className="btn btn-primary btn-small" disabled={busyId === r.rule_id}
                    onClick={() => change(r, 'activate')}>
                    Aktifleştir
                  </button>
                )}
                {!isAdmin && r.approval_status === 'ACTIVE' && (
                  <button type="button" className="btn btn-light btn-small" disabled={busyId === r.rule_id}
                    onClick={() => openVersion(r)}>
                    Değiştir (yeni sürüm)
                  </button>
                )}
                {r.approval_status !== 'RETIRED' && (
                  <button type="button" className="btn btn-danger btn-small" disabled={busyId === r.rule_id}
                    onClick={() => change(r, 'retire')}>
                    {isAdmin ? 'Devre dışı bırak' : 'Kullanımdan kaldır'}
                  </button>
                )}
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  )
}
