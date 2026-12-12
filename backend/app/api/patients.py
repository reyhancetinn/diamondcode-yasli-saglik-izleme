"""Hasta çözümleme (ekranlar için yardımcı).

Ölçüm (DC-09) ve laboratuvar (DC-10) ekranları, kullanıcının erişebildiği
hastaları buradan alır:
    GET /api/patients/accessible -> [{patient_id, full_name, birth_date}]

Dönen küme:
- Hasta: yalnızca kendisi.
- Atanmış doktor: ACTIVE atandığı hastalar.
- Bakıcı: ölçüm veya laboratuvar görme izni olduğu hastalar.
- Yönetici: boş (sağlık verisine erişmez, BR-27).
"""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.db.session import get_db

router = APIRouter(prefix="/patients", tags=["patients"])


class AccessiblePatient(BaseModel):
    patient_id: int
    full_name: str
    birth_date: date


@router.get("/accessible", response_model=list[AccessiblePatient])
def list_accessible_patients(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        text(
            """
            SELECT DISTINCT p.patient_id, u.full_name, p.birth_date
            FROM Patients p
            JOIN Users u ON u.user_id = p.user_id
            LEFT JOIN PatientAssignments pa
                   ON pa.patient_id = p.patient_id
                  AND pa.status = 'ACTIVE'
                  AND pa.assignee_user_id = :uid
            WHERE p.user_id = :uid
               OR pa.assignment_type = 'DOCTOR'
               OR (pa.assignment_type = 'CAREGIVER' AND (pa.can_view_readings = 1 OR pa.can_view_labs = 1))
            ORDER BY u.full_name
            """
        ),
        {"uid": user.user_id},
    ).mappings().all()
    return [AccessiblePatient(**r) for r in rows]
