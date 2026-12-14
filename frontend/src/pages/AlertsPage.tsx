import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { ApiError, apiGet, apiPost, type AlertDetail } from '../api/client'
import { ALERT_STATUS_LABEL, SEVERITY_LABEL, formatTime } from '../api/alertLabels'
import { READING_LABELS } from '../api/readingTypes'
import { useAuth } from '../auth/AuthContext'

// D4: Uyarı Merkezi (FR-31–FR-34). Aynı ekranı üç rol kullanır:
//  - Hasta ve uyarı izni olan bakıcı: uyarıları önem rengine göre görür, "Gördüm" der.
//  - Atanmış doktor: ayrıca "İncelemeye al" ve not yazarak "Kapat".
// Hangi butonun görüneceğine backend karar verir (can_acknowledge / can_review / can_resolve);
// aşama atlama ve yetki kontrolleri de backend'de yapılır.

type Filter = 'open' | 'review' | 'all'

export default function AlertsPage() {
  const { user } = useAuth()
  const isDoctor = user?.role === 'DOKTOR'

  const [alerts, setAlerts] = useState<AlertDetail[] | null>(null)
  const [filter, setFilter] = useState<Filter>('open')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [closingId, setClosingId] = useState<number | null>(null)
  const [note, setNote] = useState('')
  const [noteError, setNoteError] = useState<string | null>(null)

  const load = useCallback(() => {
    setError(null)
    const query = filter === 'all' ? '?only_open=false' : ''
    apiGet<AlertDetail[]>(`/alerts${query}`)
      .then(setAlerts)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Uyarılar yüklenemedi.'))
  }, [filter])

  useEffect(load, [load])

  const shown = useMemo(() => {
    if (!alerts) return []
    if (filter === 'review') return alerts.filter((a) => a.can_review || a.can_resolve)
    return alerts
  }, [alerts, filter])

  async function act(alert: AlertDetail, action: 'acknowledge' | 'review' | 'resolve', body?: unknown) {
    setBusyId(alert.alert_id)
    setError(null)
    setNotice(null)
    try {
      const updated = await apiPost<AlertDetail>(`/alerts/${alert.alert_id}/${action}`, body)
      setAlerts((list) => (list ?? []).map((a) => (a.alert_id === updated.alert_id ? updated : a)))
      setNotice(
        action === 'acknowledge'
          ? 'Uyarıyı gördüğünüz kaydedildi.'
          : action === 'review'
            ? 'Uyarı incelemeye alındı.'
            : 'Uyarı kapatıldı.',
      )
      if (action === 'resolve') {
        setClosingId(null)
        setNote('')
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'İşlem yapılamadı.')
    } finally {
      setBusyId(null)
    }
  }

  function submitClose(e: FormEvent, alert: AlertDetail) {
    e.preventDefault()
    if (note.trim().length < 3) {
      setNoteError('Kapatma notu zorunludur (en az 3 karakter).')
      return
    }
    act(alert, 'resolve', { review_note: note.trim() })
  }

  const hasUrgent = shown.some((a) => a.severity === 'URGENT' && a.status !== 'RESOLVED')

  return (
    <section>
      <h1>Uyarı Merkezi</h1>
      <p className="muted">
        {isDoctor
          ? 'Atandığınız hastaların uyarıları. Görülen uyarıyı incelemeye alın, değerlendirdikten sonra not yazarak kapatın.'
          : 'Ölçümlerinize göre oluşan uyarılar. Uyarıyı okuduğunuzda “Gördüm” butonuna basın.'}
      </p>

      <div className="filter-row" role="group" aria-label="Uyarı filtresi">
        <button type="button" className={`btn btn-small ${filter === 'open' ? 'btn-primary' : 'btn-light'}`}
          aria-pressed={filter === 'open'} onClick={() => setFilter('open')}>
          Açık uyarılar
        </button>
        {isDoctor && (
          <button type="button" className={`btn btn-small ${filter === 'review' ? 'btn-primary' : 'btn-light'}`}
            aria-pressed={filter === 'review'} onClick={() => setFilter('review')}>
            Benim işlem yapmam gerekenler
          </button>
        )}
        <button type="button" className={`btn btn-small ${filter === 'all' ? 'btn-primary' : 'btn-light'}`}
          aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>
          Tümü (kapatılanlar dahil)
        </button>
      </div>

      {notice && <p className="alert alert-ok" role="status">{notice}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {alerts === null && !error && <p>Yükleniyor…</p>}
      {alerts && shown.length === 0 && <p className="alert alert-ok">Gösterilecek uyarı yok.</p>}

      {hasUrgent && (
        <p className="alert alert-error" role="alert">
          Bu bilgi tanı değildir. Acil durum hissediyorsanız 112&apos;yi arayın; sistem müdahale garantisi vermez.
        </p>
      )}

      <ul className="alert-list">
        {shown.map((a) => (
          <li key={a.alert_id} className={`alert-item sev-${a.severity.toLowerCase()}`}>
            <div className="alert-top">
              <strong>{SEVERITY_LABEL[a.severity]}</strong>
              <span className="badge badge-status">{ALERT_STATUS_LABEL[a.status]}</span>
              {a.occurrence_count > 1 && <span className="muted">{a.occurrence_count} kez tekrarlandı</span>}
            </div>
            <p className="alert-message">{a.message}</p>
            <p className="hint">
              {user?.role !== 'HASTA' && <>Hasta: <strong>{a.patient_name}</strong> · </>}
              {READING_LABELS[a.reading_type]} · Kural: {a.rule_name} · Oluştu: {formatTime(a.generated_at)}
            </p>
            {a.acknowledged_at && (
              <p className="hint">Gören: {a.acknowledged_by_name} · {formatTime(a.acknowledged_at)}</p>
            )}
            {a.reviewed_at && (
              <p className="hint">
                {a.status === 'RESOLVED' ? 'Kapatan' : 'İnceleyen'}: {a.reviewed_by_name} · {formatTime(a.reviewed_at)}
              </p>
            )}
            {a.review_note && <p className="review-note">Doktor notu: {a.review_note}</p>}

            <div className="card-actions">
              {a.can_acknowledge && (
                <button type="button" className="btn btn-primary btn-big" disabled={busyId === a.alert_id}
                  onClick={() => act(a, 'acknowledge')}>
                  Gördüm
                </button>
              )}
              {a.can_review && (
                <button type="button" className="btn btn-primary" disabled={busyId === a.alert_id}
                  onClick={() => act(a, 'review')}>
                  İncelemeye al
                </button>
              )}
              {a.can_resolve && closingId !== a.alert_id && (
                <button type="button" className="btn btn-light" onClick={() => {
                  setClosingId(a.alert_id)
                  setNote('')
                  setNoteError(null)
                }}>
                  Not yazıp kapat
                </button>
              )}
            </div>

            {a.can_resolve && closingId === a.alert_id && (
              <form className="close-form" onSubmit={(e) => submitClose(e, a)} noValidate>
                <label htmlFor={`note-${a.alert_id}`}>Kapatma notu (zorunlu)</label>
                <textarea id={`note-${a.alert_id}`} rows={3} maxLength={2000} value={note}
                  aria-invalid={noteError !== null} aria-describedby={noteError ? `note-err-${a.alert_id}` : undefined}
                  placeholder="Hasta arandı, değer kontrol edildi."
                  onChange={(e) => { setNote(e.target.value); setNoteError(null) }} />
                {noteError && <p id={`note-err-${a.alert_id}`} className="field-error">{noteError}</p>}
                <div className="card-actions">
                  <button type="submit" className="btn btn-primary" disabled={busyId === a.alert_id}>Kapat</button>
                  <button type="button" className="btn btn-light" onClick={() => setClosingId(null)}>Vazgeç</button>
                </div>
              </form>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
