"""Hasta bazlı erişim denetimi (DC-09 / DC-10 ortak).

Bir kullanıcının belirli bir hasta üzerindeki yetkilerini tek yerden çözer.
Ölçüm (DC-09) ve laboratuvar (DC-10) uç noktaları bunu kullanır; böylece
"kim neyi görebilir/girebilir" kuralı tek bir doğru kaynaktan gelir.

Kurallar (SRS / Diamond Code Toplantı 1):
- Hastanın kendisi: kendi kayıtlarını görür ve girer.
- Atanmış doktor (ACTIVE, assignment_type='DOCTOR'): görür, girer, iptal eder.
- Bakıcı (ACTIVE, assignment_type='CAREGIVER'): YALNIZCA kendisine verilen
  izinler kadar (can_view_readings / can_enter_readings / can_view_labs).
  Bakıcı ölçüm iptal EDEMEZ (BR, Diamond Code notu).
- Yönetici sağlık verisi görmez (BR-27): hiçbir hastayla ilişkisi olmadığından
  bu fonksiyon ona yetki vermez.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class PatientAccess:
    patient_id: int
    patient_user_id: int
    is_self: bool          # kullanıcı hastanın kendisi mi
    is_doctor: bool        # bu hastaya ACTIVE atanmış doktor mu
    can_enter_readings: bool
    can_view_readings: bool
    can_view_labs: bool

    @property
    def can_void(self) -> bool:
        """Ölçüm iptali: yalnızca hasta veya atanmış doktor (bakıcı asla)."""
        return self.is_self or self.is_doctor


def get_access(db: Session, patient_id: int, user_id: int) -> PatientAccess | None:
    """Hasta yoksa None (çağıran 404 döner); varsa kullanıcının yetkileri."""
    patient = db.execute(
        text("SELECT patient_id, user_id FROM Patients WHERE patient_id = :pid"),
        {"pid": patient_id},
    ).mappings().first()
    if patient is None:
        return None

    is_self = patient["user_id"] == user_id

    rows = db.execute(
        text(
            """
            SELECT assignment_type, can_view_readings, can_view_labs, can_enter_readings
            FROM PatientAssignments
            WHERE patient_id = :pid AND assignee_user_id = :uid AND status = 'ACTIVE'
            """
        ),
        {"pid": patient_id, "uid": user_id},
    ).mappings().all()

    is_doctor = any(r["assignment_type"] == "DOCTOR" for r in rows)
    caregiver = [r for r in rows if r["assignment_type"] == "CAREGIVER"]

    def cg_flag(flag: str) -> bool:
        return any(bool(r[flag]) for r in caregiver)

    return PatientAccess(
        patient_id=patient["patient_id"],
        patient_user_id=patient["user_id"],
        is_self=is_self,
        is_doctor=is_doctor,
        # BR-26: doktor ölçüm EKLEYEMEZ (yalnızca okur ve gerekçeyle iptal eder); FR-13 aktörleri
        # hasta ve ölçüm girme izinli bakıcıdır.
        can_enter_readings=is_self or cg_flag("can_enter_readings"),
        can_view_readings=is_self or is_doctor or cg_flag("can_view_readings"),
        can_view_labs=is_self or is_doctor or cg_flag("can_view_labs"),
    )
