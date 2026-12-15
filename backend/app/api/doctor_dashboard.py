"""Doktor paneli (DC-15 · G2).

GET /api/doctor/dashboard  -> doktorun atanmış hastaları ve bekleyen uyarı sayıları

Kurallar (SRS FR-41, FR-42; BR-26):
- Yalnızca DOKTOR erişir; diğer roller 403 alır (ACCESS_DENIED kaydı require_role'den).
- Yalnızca doktora ATANMIŞ (status = 'ACTIVE') hastalar listelenir. Atama sonlanan
  hasta panelden düşer.
- "Açık uyarı": kapatılmamış (RESOLVED olmayan) uyarı.
  "İncelemenizi bekleyen": hasta / bakıcı "Gördüm" dediği (ACKNOWLEDGED) uyarı;
  doktorun sıradaki adımı onu incelemeye almaktır.
- Hastaya tıklayınca ölçümler (DC-09) ve laboratuvar sonuçları (DC-10) sayfaları
  açılır; bu uç nokta yalnızca özet döner.
- Liste önce acil uyarısı olan, sonra açık uyarısı çok olan hastaya göre sıralanır.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db

router = APIRouter(prefix="/doctor", tags=["doctor"])


class LastReading(BaseModel):
    reading_type: str
    value_primary: float
    value_secondary: float | None
    unit: str
    measured_at: datetime


class DashboardPatient(BaseModel):
    patient_id: int
    full_name: str
    birth_date: date
    age: int
    assigned_since: date
    open_alerts: int
    urgent_alerts: int
    awaiting_review: int
    last_reading: LastReading | None


class DashboardTotals(BaseModel):
    patients: int
    open_alerts: int
    urgent_alerts: int
    awaiting_review: int
    under_review: int
    active_rules: int


class DoctorDashboard(BaseModel):
    totals: DashboardTotals
    patients: list[DashboardPatient]


def _age(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


@router.get("/dashboard", response_model=DoctorDashboard)
def doctor_dashboard(
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        text(
            """
            SELECT p.patient_id, u.full_name, p.birth_date, pa.start_date AS assigned_since,
                   COALESCE(SUM(a.status <> 'RESOLVED'), 0)                            AS open_alerts,
                   COALESCE(SUM(a.status <> 'RESOLVED' AND a.severity = 'URGENT'), 0)  AS urgent_alerts,
                   COALESCE(SUM(a.status = 'ACKNOWLEDGED'), 0)                         AS awaiting_review,
                   COALESCE(SUM(a.status = 'UNDER_REVIEW'), 0)                         AS under_review
            FROM PatientAssignments pa
            JOIN Patients p ON p.patient_id = pa.patient_id
            JOIN Users u    ON u.user_id = p.user_id
            LEFT JOIN Alerts a ON a.patient_id = p.patient_id
            WHERE pa.assignee_user_id = :uid AND pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE'
            GROUP BY p.patient_id, u.full_name, p.birth_date, pa.start_date
            ORDER BY urgent_alerts DESC, open_alerts DESC, u.full_name
            """
        ),
        {"uid": doctor.user_id},
    ).mappings().all()

    # Her hastanın en son geçerli (iptal edilmemiş) ölçümü
    last: dict[int, LastReading] = {}
    ids = [r["patient_id"] for r in rows]
    if ids:
        # Hasta başına tek satır: (patient_id, measured_at) indeksinde geriye doğru ilk geçerli ölçüm.
        # Tüm ölçümleri çekmek 10.000 ölçümlü hastada paneli yavaşlatıyordu (NFR-12).
        params = {f"p{i}": pid for i, pid in enumerate(ids)}
        sql = " UNION ALL ".join(
            f"""(SELECT h.patient_id, h.reading_type, h.value_primary, h.value_secondary, h.unit, h.measured_at
                 FROM HealthReadings h
                 WHERE h.patient_id = :p{i} AND h.status = 'ACTIVE'
                 ORDER BY h.measured_at DESC, h.reading_id DESC LIMIT 1)"""
            for i in range(len(ids))
        )
        for r in db.execute(text(sql), params).mappings():
            last[r["patient_id"]] = LastReading(**{k: r[k] for k in LastReading.model_fields})

    today = date.today()
    patients = [
        DashboardPatient(
            patient_id=r["patient_id"],
            full_name=r["full_name"],
            birth_date=r["birth_date"],
            age=_age(r["birth_date"], today),
            assigned_since=r["assigned_since"],
            open_alerts=int(r["open_alerts"]),
            urgent_alerts=int(r["urgent_alerts"]),
            awaiting_review=int(r["awaiting_review"]),
            last_reading=last.get(r["patient_id"]),
        )
        for r in rows
    ]

    active_rules = db.execute(
        text(
            """
            SELECT COUNT(*) FROM AlertRules ar
            WHERE ar.approval_status = 'ACTIVE' AND (ar.patient_id IS NULL OR EXISTS (
                SELECT 1 FROM PatientAssignments pa
                WHERE pa.patient_id = ar.patient_id AND pa.assignee_user_id = :uid
                  AND pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE'))
            """
        ),
        {"uid": doctor.user_id},
    ).scalar()

    totals = DashboardTotals(
        patients=len(patients),
        open_alerts=sum(p.open_alerts for p in patients),
        urgent_alerts=sum(p.urgent_alerts for p in patients),
        awaiting_review=sum(p.awaiting_review for p in patients),
        under_review=sum(int(r["under_review"]) for r in rows),
        active_rules=int(active_rules or 0),
    )
    return DoctorDashboard(totals=totals, patients=patients)
