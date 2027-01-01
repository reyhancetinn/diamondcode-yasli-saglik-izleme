"""Hasta çözümleme (ekranlar için yardımcı).

Ölçüm (DC-09) ve laboratuvar (DC-10) ekranları, kullanıcının erişebildiği
hastaları buradan alır:
    GET /api/patients/accessible -> [{patient_id, full_name, birth_date}]

Dönen küme:
- Hasta: yalnızca kendisi.
- Atanmış doktor: ACTIVE atandığı hastalar.
- Bakıcı: ölçüm görme, ölçüm girme veya laboratuvar görme izni olduğu hastalar.

Her hasta için kullanıcının izinleri de döner; ekranlar formu/listeyi buna göre gösterir
(FR-42: izin dışı alan arayüzde görünmez).
- Yönetici: boş (sağlık verisine erişmez, BR-27).
"""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, get_current_user, require_role
from app.db.session import get_db

router = APIRouter(prefix="/patients", tags=["patients"])


class AccessiblePatient(BaseModel):
    patient_id: int
    full_name: str
    birth_date: date
    can_view_readings: bool
    can_enter_readings: bool
    can_view_labs: bool
    can_void: bool


@router.get("/accessible", response_model=list[AccessiblePatient])
def list_accessible_patients(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        text(
            """
            SELECT p.patient_id, u.full_name, p.birth_date,
                   MAX(p.user_id = :uid) AS is_self,
                   MAX(pa.assignment_type = 'DOCTOR') AS is_doctor,
                   MAX(pa.assignment_type = 'CAREGIVER' AND pa.can_view_readings = 1) AS cg_view,
                   MAX(pa.assignment_type = 'CAREGIVER' AND pa.can_enter_readings = 1) AS cg_enter,
                   MAX(pa.assignment_type = 'CAREGIVER' AND pa.can_view_labs = 1) AS cg_labs
            FROM Patients p
            JOIN Users u ON u.user_id = p.user_id
            LEFT JOIN PatientAssignments pa
                   ON pa.patient_id = p.patient_id
                  AND pa.status = 'ACTIVE'
                  AND pa.assignee_user_id = :uid
            WHERE p.user_id = :uid
               OR pa.assignment_type = 'DOCTOR'
               OR (pa.assignment_type = 'CAREGIVER'
                   AND (pa.can_view_readings = 1 OR pa.can_enter_readings = 1 OR pa.can_view_labs = 1))
            GROUP BY p.patient_id, u.full_name, p.birth_date
            ORDER BY u.full_name
            """
        ),
        {"uid": user.user_id},
    ).mappings().all()
    out: list[AccessiblePatient] = []
    for r in rows:
        is_self, is_doctor = bool(r["is_self"]), bool(r["is_doctor"])
        out.append(
            AccessiblePatient(
                patient_id=r["patient_id"], full_name=r["full_name"], birth_date=r["birth_date"],
                can_view_readings=is_self or is_doctor or bool(r["cg_view"]),
                can_enter_readings=is_self or bool(r["cg_enter"]),   # doktor ölçüm girmez (BR-26)
                can_view_labs=is_self or is_doctor or bool(r["cg_labs"]),
                can_void=is_self or is_doctor,                        # bakıcı iptal edemez
            )
        )
    return out


class AssignedDoctor(BaseModel):
    full_name: str
    specialty: str | None
    institution: str | None


@router.get("/me/doctors", response_model=list[AssignedDoctor])
def my_doctors(
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    """Hastanın kendi aktif doktorları. Kişisel iletişim bilgilerini döndürmez."""
    return db.execute(
        text("""
            SELECT u.full_name, d.specialty, d.institution
            FROM Users u
            JOIN Roles r ON r.role_id = u.role_id AND r.role_name = 'DOKTOR'
            LEFT JOIN Doctors d ON d.user_id = u.user_id
            WHERE u.is_active = 1 AND EXISTS (
                SELECT 1 FROM PatientAssignments a
                JOIN Patients p ON p.patient_id = a.patient_id
                WHERE p.user_id = :uid AND a.assignee_user_id = u.user_id
                  AND a.assignment_type = 'DOCTOR' AND a.status = 'ACTIVE'
            )
            ORDER BY u.full_name, u.user_id
        """),
        {"uid": user.user_id},
    ).mappings().all()
