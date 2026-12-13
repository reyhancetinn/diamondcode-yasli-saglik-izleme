"""Uyarı durumları (DC-13).

GET  /api/alerts                          -> kullanıcının görebildiği uyarılar
POST /api/alerts/{alert_id}/acknowledge   -> "Gördüm"      (NOTIFIED -> ACKNOWLEDGED)
POST /api/alerts/{alert_id}/review        -> incelemeye al (ACKNOWLEDGED -> UNDER_REVIEW)
POST /api/alerts/{alert_id}/resolve       -> kapat         (UNDER_REVIEW -> RESOLVED, not zorunlu)

Kurallar (SRS FR-31-FR-34, BR-19; Diamond Code notları):
- Uyarıyı kural motoru üretir ve durumunu sistem NOTIFIED yapar (DC-08).
- Durum sırası NEW -> NOTIFIED -> ACKNOWLEDGED -> UNDER_REVIEW -> RESOLVED.
  Aşama atlanamaz (ör. NOTIFIED -> RESOLVED reddedilir, 409).
- Kim görür / "Gördüm" der: hastanın kendisi, uyarı alma izni (can_receive_alerts)
  olan bakıcı ve hastaya atanmış doktor.
- İnceleme ve kapatma: YALNIZCA hastaya atanmış doktor. Kapatırken not zorunludur.
- Yönetici sağlık verisi görmez (BR-27): uyarı uç noktalarına erişemez (403).
- Her geçişte kim / ne zaman kaydedilir: Alerts'teki acknowledged_* ve reviewed_*
  alanları ile AuditLogs (ALERT_ACKNOWLEDGED, ALERT_REVIEW_STARTED, ALERT_RESOLVED).
  AuditLogs.details alanına sağlık verisi (ölçüm değeri, not) yazılmaz.
"""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/alerts", tags=["alerts"])

AlertStatus = Literal["NEW", "NOTIFIED", "ACKNOWLEDGED", "UNDER_REVIEW", "RESOLVED"]
ALL_ROLES = (Role.HASTA, Role.BAKICI, Role.DOKTOR)

# Hangi durumdan hangisine geçilebilir? (aşama atlanamaz)
NEXT_STATUS = {
    "acknowledge": ("NOTIFIED", "ACKNOWLEDGED"),
    "review": ("ACKNOWLEDGED", "UNDER_REVIEW"),
    "resolve": ("UNDER_REVIEW", "RESOLVED"),
}

STATUS_TR = {
    "NEW": "yeni",
    "NOTIFIED": "bildirildi",
    "ACKNOWLEDGED": "görüldü",
    "UNDER_REVIEW": "incelemede",
    "RESOLVED": "kapatıldı",
}


# ---------------------------------------------------------------- şemalar
class ResolveRequest(BaseModel):
    review_note: str = Field(min_length=3, max_length=2000)

    @field_validator("review_note")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Kapatma notu zorunludur (en az 3 karakter).")
        return v


class AlertOut(BaseModel):
    alert_id: int
    patient_id: int
    patient_name: str
    rule_id: int
    rule_name: str
    reading_type: str
    severity: str
    status: str
    message: str
    occurrence_count: int
    generated_at: datetime
    last_occurrence_at: datetime
    notified_at: datetime | None
    acknowledged_by_user_id: int | None
    acknowledged_by_name: str | None
    acknowledged_at: datetime | None
    reviewed_by_user_id: int | None
    reviewed_by_name: str | None
    reviewed_at: datetime | None
    review_note: str | None
    evidence_reading_ids: list[int] | None
    # Bu kullanıcı bu uyarıda hangi işlemleri yapabilir? (ekran butonları için)
    can_acknowledge: bool
    can_review: bool
    can_resolve: bool


# ---------------------------------------------------------------- yardımcılar
_SELECT = """
    SELECT a.alert_id, a.patient_id, pu.full_name AS patient_name,
           a.rule_id, r.name AS rule_name, r.reading_type,
           a.severity, a.status, a.message, a.occurrence_count,
           a.generated_at, a.last_occurrence_at, a.notified_at,
           a.acknowledged_by_user_id, au.full_name AS acknowledged_by_name, a.acknowledged_at,
           a.reviewed_by_user_id, ru.full_name AS reviewed_by_name, a.reviewed_at,
           a.review_note, a.evidence_reading_ids
    FROM Alerts a
    JOIN Patients p   ON p.patient_id = a.patient_id
    JOIN Users pu     ON pu.user_id = p.user_id
    JOIN AlertRules r ON r.rule_id = a.rule_id
    LEFT JOIN Users au ON au.user_id = a.acknowledged_by_user_id
    LEFT JOIN Users ru ON ru.user_id = a.reviewed_by_user_id
"""

# Kullanıcının uyarılarını görebildiği hastalar: kendisi, atanmış doktor,
# uyarı alma izni olan bakıcı.
_VISIBLE = """
    (p.user_id = :uid OR EXISTS (
        SELECT 1 FROM PatientAssignments pa
        WHERE pa.patient_id = a.patient_id AND pa.assignee_user_id = :uid AND pa.status = 'ACTIVE'
          AND (pa.assignment_type = 'DOCTOR'
               OR (pa.assignment_type = 'CAREGIVER' AND pa.can_receive_alerts = 1))))
"""

_ORDER = """
    ORDER BY (a.status = 'RESOLVED'),
             FIELD(a.severity, 'URGENT', 'WARNING', 'INFO'),
             a.last_occurrence_at DESC, a.alert_id DESC
"""


def _relation(db: Session, user: CurrentUser, patient_id: int) -> tuple[bool, bool]:
    """(uyarıyı görebilir mi, atanmış doktor mu)"""
    is_self = db.execute(
        text("SELECT 1 FROM Patients WHERE patient_id = :pid AND user_id = :uid"),
        {"pid": patient_id, "uid": user.user_id},
    ).first() is not None
    rows = db.execute(
        text(
            """
            SELECT assignment_type, can_receive_alerts FROM PatientAssignments
            WHERE patient_id = :pid AND assignee_user_id = :uid AND status = 'ACTIVE'
            """
        ),
        {"pid": patient_id, "uid": user.user_id},
    ).mappings().all()
    is_doctor = any(r["assignment_type"] == "DOCTOR" for r in rows)
    caregiver_ok = any(r["assignment_type"] == "CAREGIVER" and r["can_receive_alerts"] for r in rows)
    return (is_self or is_doctor or caregiver_ok, is_doctor)


def _to_out(row, is_doctor: bool) -> AlertOut:
    data = dict(row)
    ev = data.get("evidence_reading_ids")
    if isinstance(ev, (str, bytes)):
        data["evidence_reading_ids"] = json.loads(ev)
    st = data["status"]
    data["can_acknowledge"] = st == "NOTIFIED"
    data["can_review"] = is_doctor and st == "ACKNOWLEDGED"
    data["can_resolve"] = is_doctor and st == "UNDER_REVIEW"
    return AlertOut(**data)


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _deny(db: Session, request: Request, user: CurrentUser, patient_id: int, reason: str) -> HTTPException:
    log_action(
        db, "ACCESS_DENIED", "DENIED", user_id=user.user_id, patient_id=patient_id,
        entity_type="Alerts", ip_address=_ip(request),
        details=f"{request.method} {request.url.path} ({reason})",
    )
    db.commit()
    return HTTPException(status.HTTP_403_FORBIDDEN, "Bu uyarı için yetkiniz yok.")


def _transition(
    db: Session, request: Request, user: CurrentUser, alert_id: int, action: str,
    note: str | None = None,
) -> AlertOut:
    """Tek bir durum geçişini yapar: yetki, aşama sırası, kayıt, denetim."""
    alert = db.execute(
        text("SELECT alert_id, patient_id, status FROM Alerts WHERE alert_id = :id FOR UPDATE"),
        {"id": alert_id},
    ).mappings().first()
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Uyarı bulunamadı.")

    can_see, is_doctor = _relation(db, user, alert["patient_id"])
    if not can_see:
        raise _deny(db, request, user, alert["patient_id"], "hastayla ilişkisi yok")
    if action in ("review", "resolve") and not is_doctor:
        raise _deny(db, request, user, alert["patient_id"], "yalnızca atanmış doktor")

    expected, new_status = NEXT_STATUS[action]
    current = alert["status"]
    if current != expected:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Bu işlem yalnızca '{STATUS_TR[expected]}' durumundaki uyarıda yapılabilir; "
            f"uyarı şu an '{STATUS_TR[current]}'. Aşama atlanamaz.",
        )

    if action == "acknowledge":
        sql = """UPDATE Alerts SET status = 'ACKNOWLEDGED', acknowledged_by_user_id = :uid,
                 acknowledged_at = UTC_TIMESTAMP() WHERE alert_id = :id"""
        audit = "ALERT_ACKNOWLEDGED"
    elif action == "review":
        sql = """UPDATE Alerts SET status = 'UNDER_REVIEW', reviewed_by_user_id = :uid,
                 reviewed_at = UTC_TIMESTAMP() WHERE alert_id = :id"""
        audit = "ALERT_REVIEW_STARTED"
    else:
        sql = """UPDATE Alerts SET status = 'RESOLVED', reviewed_by_user_id = :uid,
                 reviewed_at = UTC_TIMESTAMP(), review_note = :note WHERE alert_id = :id"""
        audit = "ALERT_RESOLVED"

    db.execute(text(sql), {"uid": user.user_id, "id": alert_id, "note": note})
    log_action(
        db, audit, "SUCCESS", user_id=user.user_id, patient_id=alert["patient_id"],
        entity_type="Alerts", entity_id=alert_id, ip_address=_ip(request),
        details=f"{current} -> {new_status}",
    )
    db.commit()
    row = db.execute(text(_SELECT + " WHERE a.alert_id = :id"), {"id": alert_id}).mappings().first()
    return _to_out(row, is_doctor)


# ---------------------------------------------------------------- uç noktalar
@router.get("", response_model=list[AlertOut])
def list_alerts(
    only_open: bool = Query(default=True, description="true: kapatılmamış uyarılar"),
    alert_status: AlertStatus | None = Query(default=None, alias="status"),
    patient_id: int | None = Query(default=None, gt=0),
    user: CurrentUser = Depends(require_role(*ALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Kullanıcının görebildiği uyarılar; açık olanlar önce, sonra önem sırası."""
    where = [_VISIBLE]
    params: dict = {"uid": user.user_id}
    if alert_status:
        where.append("a.status = :st")
        params["st"] = alert_status
    elif only_open:
        where.append("a.status <> 'RESOLVED'")
    if patient_id:
        where.append("a.patient_id = :pid")
        params["pid"] = patient_id
    rows = db.execute(text(_SELECT + " WHERE " + " AND ".join(where) + _ORDER), params).mappings().all()

    doctor_of = set()
    if user.role == Role.DOKTOR:
        doctor_of = {
            r[0] for r in db.execute(
                text("""SELECT patient_id FROM PatientAssignments WHERE assignee_user_id = :uid
                        AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"""),
                {"uid": user.user_id},
            ).all()
        }
    return [_to_out(r, r["patient_id"] in doctor_of) for r in rows]


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge_alert(
    alert_id: int,
    request: Request,
    user: CurrentUser = Depends(require_role(*ALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Gördüm: hasta, uyarı izni olan bakıcı veya atanmış doktor."""
    return _transition(db, request, user, alert_id, "acknowledge")


@router.post("/{alert_id}/review", response_model=AlertOut)
def review_alert(
    alert_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """İncelemeye al: yalnızca hastaya atanmış doktor."""
    return _transition(db, request, doctor, alert_id, "review")


@router.post("/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: int,
    body: ResolveRequest,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Kapat: yalnızca atanmış doktor, not zorunlu."""
    return _transition(db, request, doctor, alert_id, "resolve", note=body.review_note)
