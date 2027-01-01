"""Doktor paneli ve hasta dosyası (DC-15 · G2; Proje 3: D1, D2, D6).

GET /api/doctor/dashboard              -> doktorun atanmış hastaları, bekleyen uyarılar ve tahliller
GET /api/doctor/patients/{patient_id}  -> hasta dosyasının "Özet" sekmesi (tek hasta)

Kurallar (SRS FR-41, FR-42; BR-26):
- Yalnızca DOKTOR erişir; diğer roller 403 alır (ACCESS_DENIED kaydı require_role'den).
- Yalnızca doktora ATANMIŞ (status = 'ACTIVE') hastalar listelenir. Atama sonlanan
  hasta panelden düşer.
- "Açık uyarı": kapatılmamış (RESOLVED olmayan) uyarı.
  "Ele almanızı bekleyen": doktorun henüz ele almadığı (NOTIFIED / ACKNOWLEDGED) uyarı.
- Hasta kartı, hastanın son 90 günde ölçülen her türünün son değerini gösterir;
  o türde açık uyarı varsa değer işaretlenir (D2). Tek bir "son ölçüm" yanıltıcıydı.
- "Yorum bekleyen tahliller": doktor yorumu yazılmamış tahliller; referans dışı
  olanlar işaretlenir (D6).
- Hastaya tıklayınca hasta dosyası açılır (D1); ölçüm, tahlil ve uyarılar orada
  sekmelerdedir. Bu uç noktalar yalnızca özet döner; sağlık verisinin ayrıntısı
  ilgili modüllerin uç noktalarındadır.
- Hasta dosyası özetini yalnızca hastaya ATANMIŞ doktor açar; diğerleri 403 alır ve
  ACCESS_DENIED yazılır.
- Liste önce acil uyarısı olan, sonra açık uyarısı çok olan hastaya göre sıralanır.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/doctor", tags=["doctor"])


class LastReading(BaseModel):
    reading_type: str
    value_primary: float
    value_secondary: float | None
    unit: str
    measured_at: datetime


class LastValue(LastReading):
    flagged: bool  # bu türde açık uyarı var


class PendingLab(BaseModel):
    lab_id: int
    patient_id: int
    patient_name: str
    test_name: str
    result_value: float
    unit: str
    ref_range_low: float | None
    ref_range_high: float | None
    out_of_range: bool
    collected_at: date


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
    last_values: list[LastValue]
    labs_awaiting_comment: int


class DashboardTotals(BaseModel):
    patients: int
    open_alerts: int
    urgent_alerts: int
    awaiting_review: int
    under_review: int
    active_rules: int
    labs_awaiting_comment: int


class DoctorDashboard(BaseModel):
    totals: DashboardTotals
    patients: list[DashboardPatient]
    pending_labs: list[PendingLab]


class CaregiverBrief(BaseModel):
    full_name: str
    phone: str | None
    can_view_readings: bool
    can_view_labs: bool
    can_receive_alerts: bool
    can_enter_readings: bool


class PatientFile(BaseModel):
    patient_id: int
    full_name: str
    birth_date: date
    age: int
    gender: str | None
    height_cm: float
    phone: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    assigned_since: date
    last_values: list[LastValue]
    open_alerts: int
    urgent_alerts: int
    awaiting_review: int
    unwell_reported: bool
    labs_awaiting_comment: int
    recent_labs: list[PendingLab]
    patient_rules_active: int
    caregivers: list[CaregiverBrief]


def _age(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


_READING_ORDER = ["GLUCOSE", "BP", "HEART_RATE", "SPO2", "TEMPERATURE", "WEIGHT"]


def _last_values(db: Session, patient_ids: list[int]) -> dict[int, list[LastValue]]:
    """Hasta başına, son 90 günde ölçülmüş her türün en son geçerli değeri (D2).

    Tür başına tek satır okunur; (patient_id, measured_at) indeksi kullanılır (NFR-12).
    O türde kapatılmamış uyarı varsa değer `flagged` olur.
    """
    if not patient_ids:
        return {}
    types = db.execute(
        text(
            """
            SELECT DISTINCT patient_id, reading_type FROM HealthReadings
            WHERE patient_id IN :ids AND status = 'ACTIVE'
              AND measured_at >= UTC_TIMESTAMP() - INTERVAL 90 DAY
            """
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": patient_ids},
    ).all()
    out: dict[int, list[LastValue]] = {}
    if not types:
        return out
    flagged = {
        (r[0], r[1]) for r in db.execute(
            text(
                """
                SELECT DISTINCT a.patient_id, ar.reading_type FROM Alerts a
                JOIN AlertRules ar ON ar.rule_id = a.rule_id
                WHERE a.patient_id IN :ids AND a.status <> 'RESOLVED'
                """
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": patient_ids},
        ).all()
    }
    params: dict = {}
    parts = []
    for i, (pid, rtype) in enumerate(types):
        params[f"p{i}"], params[f"t{i}"] = pid, rtype
        parts.append(
            f"""(SELECT h.patient_id, h.reading_type, h.value_primary, h.value_secondary, h.unit, h.measured_at
                 FROM HealthReadings h
                 WHERE h.patient_id = :p{i} AND h.reading_type = :t{i} AND h.status = 'ACTIVE'
                 ORDER BY h.measured_at DESC, h.reading_id DESC LIMIT 1)"""
        )
    for r in db.execute(text(" UNION ALL ".join(parts)), params).mappings():
        out.setdefault(r["patient_id"], []).append(
            LastValue(**{k: r[k] for k in LastReading.model_fields},
                      flagged=(r["patient_id"], r["reading_type"]) in flagged)
        )
    for vals in out.values():
        vals.sort(key=lambda v: _READING_ORDER.index(v.reading_type) if v.reading_type in _READING_ORDER else 99)
    return out


def _out_of_range(value, low, high) -> bool:
    return (low is not None and value < low) or (high is not None and value > high)


def _labs(db: Session, patient_ids: list[int], only_uncommented: bool, limit: int) -> list[PendingLab]:
    if not patient_ids:
        return []
    where = "AND l.doctor_comment IS NULL" if only_uncommented else ""
    rows = db.execute(
        text(
            f"""
            SELECT l.lab_id, l.patient_id, u.full_name AS patient_name, l.test_name, l.result_value, l.unit,
                   l.ref_range_low, l.ref_range_high, l.collected_at
            FROM LaboratoryResults l
            JOIN Patients p ON p.patient_id = l.patient_id
            JOIN Users u    ON u.user_id = p.user_id
            WHERE l.patient_id IN :ids {where}
            ORDER BY l.collected_at DESC, l.lab_id DESC
            LIMIT {int(limit)}
            """
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": patient_ids},
    ).mappings().all()
    return [
        PendingLab(
            **{k: r[k] for k in ("lab_id", "patient_id", "patient_name", "test_name", "unit", "collected_at")},
            result_value=float(r["result_value"]),
            ref_range_low=float(r["ref_range_low"]) if r["ref_range_low"] is not None else None,
            ref_range_high=float(r["ref_range_high"]) if r["ref_range_high"] is not None else None,
            out_of_range=_out_of_range(r["result_value"], r["ref_range_low"], r["ref_range_high"]),
        )
        for r in rows
    ]


def _uncommented_counts(db: Session, patient_ids: list[int]) -> dict[int, int]:
    if not patient_ids:
        return {}
    return {
        r[0]: int(r[1]) for r in db.execute(
            text(
                """SELECT patient_id, COUNT(*) FROM LaboratoryResults
                   WHERE patient_id IN :ids AND doctor_comment IS NULL GROUP BY patient_id"""
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": patient_ids},
        ).all()
    }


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
                   COALESCE(SUM(a.status IN ('NOTIFIED', 'ACKNOWLEDGED')), 0)          AS awaiting_review,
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

    values = _last_values(db, ids)
    lab_counts = _uncommented_counts(db, ids)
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
            last_values=values.get(r["patient_id"], []),
            labs_awaiting_comment=lab_counts.get(r["patient_id"], 0),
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
        labs_awaiting_comment=sum(lab_counts.values()),
    )
    return DoctorDashboard(
        totals=totals, patients=patients, pending_labs=_labs(db, ids, only_uncommented=True, limit=10),
    )


@router.get("/patients/{patient_id}", response_model=PatientFile)
def patient_file(
    patient_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Hasta dosyasının özeti (D1): yalnızca hastaya atanmış doktor."""
    row = db.execute(
        text(
            """
            SELECT p.patient_id, u.full_name, p.birth_date, p.gender, p.height_cm, u.phone,
                   p.emergency_contact_name, p.emergency_contact_phone, pa.start_date AS assigned_since
            FROM PatientAssignments pa
            JOIN Patients p ON p.patient_id = pa.patient_id
            JOIN Users u    ON u.user_id = p.user_id
            WHERE pa.patient_id = :pid AND pa.assignee_user_id = :uid
              AND pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE'
            ORDER BY pa.start_date DESC LIMIT 1
            """
        ),
        {"pid": patient_id, "uid": doctor.user_id},
    ).mappings().first()
    if row is None:
        exists = db.execute(text("SELECT 1 FROM Patients WHERE patient_id = :pid"), {"pid": patient_id}).first()
        log_action(
            db, "ACCESS_DENIED", "DENIED", user_id=doctor.user_id,
            patient_id=patient_id if exists else None, entity_type="Patients",
            ip_address=request.client.host if request.client else None,
            details=f"{request.method} {request.url.path} (atanmamış doktor)",
        )
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu hastanın dosyasını görme yetkiniz yok.")

    alerts = db.execute(
        text(
            """
            SELECT COALESCE(SUM(status <> 'RESOLVED'), 0) AS open_alerts,
                   COALESCE(SUM(status <> 'RESOLVED' AND severity = 'URGENT'), 0) AS urgent_alerts,
                   COALESCE(SUM(status IN ('NOTIFIED', 'ACKNOWLEDGED')), 0) AS awaiting_review,
                   COALESCE(SUM(status <> 'RESOLVED' AND escalation_level > 0), 0) AS unwell
            FROM Alerts WHERE patient_id = :pid
            """
        ),
        {"pid": patient_id},
    ).mappings().first()
    rules = db.execute(
        text("SELECT COUNT(*) FROM AlertRules WHERE patient_id = :pid AND approval_status = 'ACTIVE'"),
        {"pid": patient_id},
    ).scalar()
    caregivers = db.execute(
        text(
            """
            SELECT u.full_name, u.phone, pa.can_view_readings, pa.can_view_labs,
                   pa.can_receive_alerts, pa.can_enter_readings
            FROM PatientAssignments pa JOIN Users u ON u.user_id = pa.assignee_user_id
            WHERE pa.patient_id = :pid AND pa.assignment_type = 'CAREGIVER' AND pa.status = 'ACTIVE'
            ORDER BY u.full_name
            """
        ),
        {"pid": patient_id},
    ).mappings().all()
    log_action(db, "PATIENT_FILE_VIEWED", "SUCCESS", user_id=doctor.user_id, patient_id=patient_id,
               entity_type="Patients", entity_id=patient_id)
    db.commit()
    return PatientFile(
        patient_id=row["patient_id"], full_name=row["full_name"], birth_date=row["birth_date"],
        age=_age(row["birth_date"], date.today()), gender=row["gender"], height_cm=float(row["height_cm"]),
        phone=row["phone"], emergency_contact_name=row["emergency_contact_name"],
        emergency_contact_phone=row["emergency_contact_phone"], assigned_since=row["assigned_since"],
        last_values=_last_values(db, [patient_id]).get(patient_id, []),
        open_alerts=int(alerts["open_alerts"]), urgent_alerts=int(alerts["urgent_alerts"]),
        awaiting_review=int(alerts["awaiting_review"]), unwell_reported=int(alerts["unwell"]) > 0,
        labs_awaiting_comment=_uncommented_counts(db, [patient_id]).get(patient_id, 0),
        recent_labs=_labs(db, [patient_id], only_uncommented=False, limit=5),
        patient_rules_active=int(rules or 0),
        caregivers=[CaregiverBrief(**{k: (bool(c[k]) if k.startswith("can_") else c[k]) for k in c.keys()})
                    for c in caregivers],
    )
