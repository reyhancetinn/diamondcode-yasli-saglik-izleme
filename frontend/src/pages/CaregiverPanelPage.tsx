import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiGet, type CaregiverPatient } from '../api/client'
import { PERMISSION_ORDER, PERMISSION_SHORT } from '../auth/caregiverPermissions'

// E3: Bakıcı paneli (FR-42). Bakıcı baktığı hastaları ve her biri için hangi izne sahip
// olduğunu görür. Verilmeyen izinler gizlenmez, "Yetki yok" olarak açıkça gösterilir;
// o alanlara ait bağlantılar ise hiç çıkmaz.
export default function CaregiverPanelPage() {
  const [patients, setPatients] = useState<CaregiverPatient[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    apiGet<CaregiverPatient[]>('/caregiver/patients')
      .then(setPatients)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Hasta listesi yüklenemedi.'))
  }, [])

  return (
    <section>
      <h2>Baktığınız kişiler</h2>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {patients === null && !error && <p>Yükleniyor…</p>}
      {patients && patients.length === 0 && (
        <p className="alert alert-ok">
          Henüz size izin veren bir hasta yok. Hasta, sizi e-posta adresinizle bulup izin verdiğinde burada görünür.
        </p>
      )}

      <div className="card-grid">
        {patients?.map((p) => (
          <article key={p.assignment_id} className="card">
            <h3>{p.patient_name}</h3>
            <ul className="perm-status">
              {PERMISSION_ORDER.map((key) => (
                <li key={key} className={p[key] ? 'perm-on' : 'perm-off'}>
                  <span>{PERMISSION_SHORT[key]}</span>
                  <strong>{p[key] ? '✔ Açık' : '✖ Yetki yok'}</strong>
                </li>
              ))}
            </ul>
            <div className="card-actions">
              {(p.can_view_readings || p.can_enter_readings) && (
                <Link className="btn btn-primary btn-small" to={`/olcumler?hasta=${p.patient_id}`}>
                  Ölçümler{p.can_enter_readings ? ' ve ölçüm girişi' : ''}
                </Link>
              )}
              {p.can_view_labs && (
                <Link className="btn btn-light btn-small" to={`/laboratuvar?hasta=${p.patient_id}`}>
                  Laboratuvar
                </Link>
              )}
            </div>
          </article>
        ))}
      </div>
      <p className="hint">
        Yetki dışı bilgiler gizlenir. İzinleri yalnızca hasta değiştirebilir ve tüm erişimler denetim günlüğüne kaydedilir.
      </p>
    </section>
  )
}
