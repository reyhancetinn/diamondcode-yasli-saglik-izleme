import type { AssignmentOptions, DoctorAssignment } from './client'

// Yönetici seçeneklerinde yalnızca aktif hesaplar yer alır.
// Askıdaki doktorun eski ataması hastayı listeden düşürmemeli.
export function unassignedPatients(options: AssignmentOptions, rows: DoctorAssignment[]) {
  const doctors = new Set(options.doctors.map(d => d.doctor_user_id))
  const assigned = new Set(
    rows.filter(row => row.status === 'ACTIVE' && doctors.has(row.doctor_user_id))
      .map(row => row.patient_id),
  )
  return options.patients.filter(p => !assigned.has(p.patient_id))
}
