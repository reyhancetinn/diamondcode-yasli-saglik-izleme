"""Uyarı durumları (DC-13; Proje 3: B3, D3, D5).

GET  /api/alerts                          -> kullanıcının görebildiği uyarılar
GET  /api/alerts/summary                  -> menü rozeti için sayılar (30 sn'de bir sorulur)
POST /api/alerts/seen                     -> ekranda açılan uyarılar "görüldü" olarak kaydedilir (otomatik)
POST /api/alerts/{alert_id}/unwell        -> hasta/yakın "Kendimi kötü hissediyorum" -> uyarı ACİL olur
POST /api/alerts/{alert_id}/acknowledge   -> tek bir uyarı için "gördü" kaydı (eski ekranlar için)
POST /api/alerts/{alert_id}/take          -> doktor "Ele al" (NOTIFIED/ACKNOWLEDGED -> UNDER_REVIEW)
POST /api/alerts/{alert_id}/review        -> /take ile aynı (eski ekranlar için)
POST /api/alerts/{alert_id}/resolve       -> doktor kapatır (UNDER_REVIEW -> RESOLVED; aksiyon + not)

Kurallar (SRS FR-31-FR-34, BR-19; Diamond Code notları; Proje 3 hoca geri bildirimi):
- Uyarıyı kural motoru üretir ve durumunu sistem NOTIFIED yapar (DC-08).
- Durum sırası NEW -> NOTIFIED -> ACKNOWLEDGED -> UNDER_REVIEW -> RESOLVED veritabanında
  aynen korunur; aşama atlanamaz (ör. NOTIFIED -> RESOLVED reddedilir, 409).
- "Gördü" bilgisi KİŞİYE GÖRE tutulur (AlertSeen) ve düğmeye basılmadan, uyarı ekranda
  açılınca kaydedilir (hoca geri bildirimi: kötü durumdaki hasta "Gördüm"e basmamalı).
  Hasta veya bakıcının görmesi uyarının durumunu değiştirmez: uyarı doktorun listesinde
  "işlem bekliyor" olarak kalır. ACKNOWLEDGED "atanmış doktor gördü" demektir.
- "Kendimi kötü hissediyorum": hasta veya uyarı izni olan yakın bildirir; uyarı ACİL (URGENT)
  olur, escalation_level artar, doktorun listesinde en üste çıkar.
- Aranacak numaralar: yakın ve doktor hastanın telefonunu, hasta ve yakın acil durum kişisini görür.
- Doktorun akışı: "Ele al" -> aksiyon seç + not yaz -> "Kapat". "Ele al" doktor henüz
  görmediyse ACKNOWLEDGED adımını da kaydeder (iki geçiş, iki denetim kaydı).
- Kim görür / "Gördüm" der: hastanın kendisi, uyarı alma izni (can_receive_alerts)
  olan bakıcı ve hastaya atanmış doktor. Kural adı yalnızca doktora gösterilir.
- Ele alma ve kapatma: YALNIZCA hastaya atanmış doktor. Kapatırken aksiyon ve not zorunludur.
- Yönetici sağlık verisi görmez (BR-27): uyarı uç noktalarına erişemez (403).
- Her geçişte kim / ne zaman kaydedilir: Alerts'teki acknowledged_* ve reviewed_*
  alanları, AlertSeen ve AuditLogs (ALERT_SEEN, ALERT_ACKNOWLEDGED, ALERT_REVIEW_STARTED,
  ALERT_RESOLVED). AuditLogs.details alanına sağlık verisi (ölçüm değeri, not) yazılmaz.
"""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/alerts", tags=["alerts"])

AlertStatus = Literal["NEW", "NOTIFIED", "ACKNOWLEDGED", "UNDER_REVIEW", "RESOLVED"]
ALL_ROLES = (Role.HASTA, Role.BAKICI, Role.DOKTOR)

# Doktorun kapatırken seçebileceği aksiyonlar (ekranda Türkçe adlarıyla gösterilir).
# Veritabanında ayrıca READING_VOIDED vardır: uyarıyı tetikleyen ölçüm iptal edilince
# sistem uyarıyı bununla kapatır (CR-12, ölçüm modülü); doktor bunu elle seçemez.
ResolutionAction = Literal[
    "PATIENT_CALLED", "MEDICATION_ADJUSTED", "APPOINTMENT_GIVEN",
    "REFERRED_EMERGENCY", "FALSE_ALARM", "OTHER",
]
# Uyarı bu durumlardayken doktorun işlem yapması bekleniyor
WAITING_DOCTOR = ("NOTIFIED", "ACKNOWLEDGED")

STATUS_TR = {
    "NEW": "yeni",
    "NOTIFIED": "bildirildi",
    "ACKNOWLEDGED": "görüldü",
    "UNDER_REVIEW": "incelemede",
    "RESOLVED": "kapatıldı",
}


# ---------------------------------------------------------------- şemalar
class ResolveRequest(BaseModel):
    resolution_action: ResolutionAction
    review_note: str = Field(min_length=3, max_length=2000)

    @field_validator("review_note")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Kapatma notu zorunludur (en az 3 karakter).")
        return v


class SeenOut(BaseModel):
    user_id: int
    full_name: str
    role: str  # HASTA / BAKICI / DOKTOR
    seen_at: datetime


class AlertOut(BaseModel):
    alert_id: int
    patient_id: int
    patient_name: str
    rule_id: int
    rule_name: str | None  # yalnızca doktora gösterilir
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
    resolution_action: str | None
    evidence_reading_ids: list[int] | None
    # Kişiye göre "Gördüm" bilgisi
    seen_by_me: bool
    seen_by: list[SeenOut]
    # Doktor henüz ele almadı mı? (hasta/bakıcı ekranında "Doktorunuz henüz bakmadı")
    waiting_doctor: bool
    # "Kendimi kötü hissediyorum" bildirimi (en son ne zaman)
    unwell_reported_at: datetime | None
    # Aranacak numaralar (ekrandaki "ara" düğmeleri için)
    patient_phone: str | None             # yakın ve doktor görür
    emergency_contact_name: str | None    # hasta ve yakın görür
    emergency_contact_phone: str | None
    can_report_unwell: bool
    # Bu kullanıcı bu uyarıda hangi işlemleri yapabilir? (ekran butonları için)
    can_acknowledge: bool
    can_take: bool
    can_review: bool  # can_take ile aynı (eski ekranlar için)
    can_resolve: bool


class AlertSummary(BaseModel):
    open: int           # görebildiği açık uyarılar
    urgent: int         # bunların acil olanları
    unseen: int         # henüz "Gördüm" demedikleri
    needs_action: int   # doktor: ele alınmayı bekleyen + kendi incelediği; diğer roller: unseen
    badge: int          # menüde gösterilecek sayı


# ---------------------------------------------------------------- yardımcılar
_SELECT = """
    SELECT a.alert_id, a.patient_id, pu.full_name AS patient_name,
           a.rule_id, r.name AS rule_name, r.reading_type,
           a.severity, a.status, a.message, a.occurrence_count,
           a.generated_at, a.last_occurrence_at, a.notified_at,
           a.acknowledged_by_user_id, au.full_name AS acknowledged_by_name, a.acknowledged_at,
           a.reviewed_by_user_id, ru.full_name AS reviewed_by_name, a.reviewed_at,
           a.review_note, a.resolution_action, a.evidence_reading_ids,
           pu.phone AS patient_phone, p.emergency_contact_name, p.emergency_contact_phone,
           (SELECT MAX(l.occurred_at) FROM AuditLogs l
             WHERE l.entity_type = 'Alerts' AND l.entity_id = a.alert_id
               AND l.action_type = 'ALERT_PATIENT_UNWELL') AS unwell_reported_at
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


def _seen_map(db: Session, alert_ids: list[int]) -> dict[int, list[dict]]:
    """alert_id -> [{user_id, full_name, role, seen_at}] (kim, ne zaman gördü)."""
    if not alert_ids:
        return {}
    rows = db.execute(
        text(
            """
            SELECT s.alert_id, s.user_id, u.full_name, r.role_name AS role, s.seen_at
            FROM AlertSeen s
            JOIN Users u ON u.user_id = s.user_id
            JOIN Roles r ON r.role_id = u.role_id
            WHERE s.alert_id IN :ids
            ORDER BY s.seen_at
            """
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": alert_ids},
    ).mappings().all()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r["alert_id"], []).append(
            {k: r[k] for k in ("user_id", "full_name", "role", "seen_at")}
        )
    return out


def _to_out(row, is_doctor: bool, user_id: int, seen: list[dict], is_self: bool = False) -> AlertOut:
    data = dict(row)
    ev = data.get("evidence_reading_ids")
    if isinstance(ev, (str, bytes)):
        data["evidence_reading_ids"] = json.loads(ev)
    st = data["status"]
    seen_by_me = any(s["user_id"] == user_id for s in seen)
    if not is_doctor:
        data["rule_name"] = None  # hastaya/bakıcıya teknik kural adı gösterilmez
    data["seen_by"] = seen
    data["seen_by_me"] = seen_by_me
    data["waiting_doctor"] = st in WAITING_DOCTOR
    if is_self:
        data["patient_phone"] = None  # hastanın kendi numarası gösterilmez
    if is_doctor:
        data["emergency_contact_name"] = data["emergency_contact_phone"] = None
    data["can_report_unwell"] = (not is_doctor) and st in ("NOTIFIED", "ACKNOWLEDGED", "UNDER_REVIEW")
    # Doktor "Gördüm" yerine doğrudan "Ele al" der; diğerleri bir kez "Gördüm" der.
    data["can_acknowledge"] = (not is_doctor) and st in ("NOTIFIED", "ACKNOWLEDGED", "UNDER_REVIEW") and not seen_by_me
    data["can_take"] = is_doctor and st in WAITING_DOCTOR
    data["can_review"] = data["can_take"]
    data["can_resolve"] = is_doctor and st == "UNDER_REVIEW"
    return AlertOut(**data)


def _out_one(db: Session, alert_id: int, user_id: int, is_doctor: bool) -> AlertOut:
    row = db.execute(text(_SELECT + " WHERE a.alert_id = :id"), {"id": alert_id}).mappings().first()
    is_self = _is_self(db, user_id, row["patient_id"])
    return _to_out(row, is_doctor, user_id, _seen_map(db, [alert_id]).get(alert_id, []), is_self)


def _is_self(db: Session, user_id: int, patient_id: int) -> bool:
    return db.execute(
        text("SELECT 1 FROM Patients WHERE patient_id = :pid AND user_id = :uid"),
        {"pid": patient_id, "uid": user_id},
    ).first() is not None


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


def _load_for_action(db: Session, request: Request, user: CurrentUser, alert_id: int, doctor_only: bool):
    alert = db.execute(
        text("SELECT alert_id, patient_id, status, acknowledged_by_user_id FROM Alerts "
             "WHERE alert_id = :id FOR UPDATE"),
        {"id": alert_id},
    ).mappings().first()
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Uyarı bulunamadı.")
    can_see, is_doctor = _relation(db, user, alert["patient_id"])
    if not can_see:
        raise _deny(db, request, user, alert["patient_id"], "hastayla ilişkisi yok")
    if doctor_only and not is_doctor:
        raise _deny(db, request, user, alert["patient_id"], "yalnızca atanmış doktor")
    return alert, is_doctor


def _audit(db: Session, request: Request, user: CurrentUser, alert, action: str, details: str) -> None:
    log_action(
        db, action, "SUCCESS", user_id=user.user_id, patient_id=alert["patient_id"],
        entity_type="Alerts", entity_id=alert["alert_id"], ip_address=_ip(request), details=details,
    )


def _conflict(expected: str, current: str) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        f"Bu işlem yalnızca {expected} uyarıda yapılabilir; uyarı şu an "
        f"'{STATUS_TR[current]}'. Aşama atlanamaz.",
    )


def _mark_seen(db: Session, alert_id: int, user_id: int) -> bool:
    """Kişinin "Gördüm" kaydını ekler; daha önce gördüyse False döner."""
    return db.execute(
        text("INSERT IGNORE INTO AlertSeen (alert_id, user_id, seen_at) VALUES (:a, :u, UTC_TIMESTAMP())"),
        {"a": alert_id, "u": user_id},
    ).rowcount == 1


def _doctor_acknowledge(db: Session, request: Request, user: CurrentUser, alert) -> None:
    """NOTIFIED -> ACKNOWLEDGED: atanmış doktor uyarıyı gördü."""
    db.execute(
        text("""UPDATE Alerts SET status = 'ACKNOWLEDGED', acknowledged_by_user_id = :uid,
                acknowledged_at = UTC_TIMESTAMP() WHERE alert_id = :id"""),
        {"uid": user.user_id, "id": alert["alert_id"]},
    )
    _audit(db, request, user, alert, "ALERT_ACKNOWLEDGED", "NOTIFIED -> ACKNOWLEDGED")


# ---------------------------------------------------------------- uç noktalar
def _doctor_patients(db: Session, user: CurrentUser) -> set[int]:
    if user.role != Role.DOKTOR:
        return set()
    return {
        r[0] for r in db.execute(
            text("""SELECT patient_id FROM PatientAssignments WHERE assignee_user_id = :uid
                    AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"""),
            {"uid": user.user_id},
        ).all()
    }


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

    doctor_of = _doctor_patients(db, user)
    seen = _seen_map(db, [r["alert_id"] for r in rows])
    own = db.execute(text("SELECT patient_id FROM Patients WHERE user_id = :uid"), {"uid": user.user_id}).scalar()
    return [
        _to_out(r, r["patient_id"] in doctor_of, user.user_id, seen.get(r["alert_id"], []),
                is_self=r["patient_id"] == own)
        for r in rows
    ]


@router.get("/summary", response_model=AlertSummary)
def alert_summary(
    user: CurrentUser = Depends(require_role(*ALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Menüdeki rozet için sayılar. Ekran bunu 30 saniyede bir sorar (D5)."""
    row = db.execute(
        text(
            """
            SELECT COUNT(*) AS open_count,
                   COALESCE(SUM(a.severity = 'URGENT'), 0) AS urgent,
                   COALESCE(SUM(NOT EXISTS (SELECT 1 FROM AlertSeen s
                                            WHERE s.alert_id = a.alert_id AND s.user_id = :uid)), 0) AS unseen,
                   COALESCE(SUM(a.status IN ('NOTIFIED', 'ACKNOWLEDGED')
                                OR (a.status = 'UNDER_REVIEW' AND a.reviewed_by_user_id = :uid)), 0) AS waiting
            FROM Alerts a
            JOIN Patients p ON p.patient_id = a.patient_id
            WHERE a.status <> 'RESOLVED' AND """ + _VISIBLE
        ),
        {"uid": user.user_id},
    ).mappings().first()
    if user.role == Role.DOKTOR:
        # Doktor için: yalnızca atandığı hastaların ele alınmayı bekleyen uyarıları
        needs_action = int(row["waiting"])
    else:
        needs_action = int(row["unseen"])
    return AlertSummary(
        open=int(row["open_count"]), urgent=int(row["urgent"]), unseen=int(row["unseen"]),
        needs_action=needs_action, badge=needs_action,
    )


class SeenRequest(BaseModel):
    alert_ids: list[int] = Field(min_length=1, max_length=200)


class SeenResult(BaseModel):
    recorded: int


@router.post("/seen", response_model=SeenResult)
def mark_seen(
    body: SeenRequest,
    user: CurrentUser = Depends(require_role(*ALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Ekranda açılan uyarıları "görüldü" olarak kaydeder; kimse düğmeye basmaz.

    Yalnızca kullanıcının görebildiği, bildirilmiş ve kapatılmamış uyarılar kaydedilir;
    diğer kimlikler sessizce atlanır. Uyarının durumu değişmez (doktor "Ele al" der).
    """
    rows = db.execute(
        text(
            "SELECT a.alert_id, a.patient_id FROM Alerts a JOIN Patients p ON p.patient_id = a.patient_id "
            "WHERE a.alert_id IN :ids AND a.status IN ('NOTIFIED', 'ACKNOWLEDGED', 'UNDER_REVIEW') AND "
            + _VISIBLE
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": sorted(set(body.alert_ids)), "uid": user.user_id},
    ).mappings().all()
    recorded = 0
    for row in rows:
        if _mark_seen(db, row["alert_id"], user.user_id):
            recorded += 1
            log_action(db, "ALERT_SEEN", "SUCCESS", user_id=user.user_id, patient_id=row["patient_id"],
                       entity_type="Alerts", entity_id=row["alert_id"], details=f"{user.role} gördü (otomatik)")
    db.commit()
    return SeenResult(recorded=recorded)


@router.post("/{alert_id}/unwell", response_model=AlertOut)
def report_unwell(
    alert_id: int,
    request: Request,
    user: CurrentUser = Depends(require_role(Role.HASTA, Role.BAKICI)),
    db: Session = Depends(get_db),
):
    """ "Kendimi kötü hissediyorum": hasta veya uyarı izni olan yakın bildirir.

    Uyarı ACİL (URGENT) olur ve doktorun listesinde en üste çıkar. Durum (kimin elinde
    olduğu) değişmez; doktor ele almışsa incelemeye devam eder.
    """
    alert, is_doctor = _load_for_action(db, request, user, alert_id, doctor_only=False)
    current = alert["status"]
    if current not in ("NOTIFIED", "ACKNOWLEDGED", "UNDER_REVIEW"):
        raise _conflict("açık", current)
    _mark_seen(db, alert_id, user.user_id)
    db.execute(
        text("""UPDATE Alerts SET severity = 'URGENT', escalation_level = escalation_level + 1,
                last_occurrence_at = UTC_TIMESTAMP() WHERE alert_id = :id"""),
        {"id": alert_id},
    )
    _audit(db, request, user, alert, "ALERT_PATIENT_UNWELL", f"{user.role} kötü hissettiğini bildirdi -> URGENT")
    db.commit()
    return _out_one(db, alert_id, user.user_id, is_doctor)


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge_alert(
    alert_id: int,
    request: Request,
    user: CurrentUser = Depends(require_role(*ALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Gördüm: hasta, uyarı izni olan bakıcı veya atanmış doktor.

    Kişiye göre kaydedilir. Hasta/bakıcı için durum değişmez; atanmış doktor
    görürse durum NOTIFIED -> ACKNOWLEDGED olur.
    """
    alert, is_doctor = _load_for_action(db, request, user, alert_id, doctor_only=False)
    current = alert["status"]
    if current in ("NEW", "RESOLVED"):
        raise _conflict("bildirilmiş ve kapatılmamış", current)
    if not _mark_seen(db, alert_id, user.user_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu uyarıyı gördüğünüz zaten kaydedildi.")
    _audit(db, request, user, alert, "ALERT_SEEN", f"{user.role} gördü")
    if is_doctor and current == "NOTIFIED":
        _doctor_acknowledge(db, request, user, alert)
    db.commit()
    return _out_one(db, alert_id, user.user_id, is_doctor)


def _take(db: Session, request: Request, doctor: CurrentUser, alert_id: int) -> AlertOut:
    alert, is_doctor = _load_for_action(db, request, doctor, alert_id, doctor_only=True)
    current = alert["status"]
    if current not in WAITING_DOCTOR:
        raise _conflict("ele alınmayı bekleyen (bildirildi/görüldü)", current)
    _mark_seen(db, alert_id, doctor.user_id)
    if current == "NOTIFIED":
        _doctor_acknowledge(db, request, doctor, alert)
    db.execute(
        text("""UPDATE Alerts SET status = 'UNDER_REVIEW', reviewed_by_user_id = :uid,
                reviewed_at = UTC_TIMESTAMP() WHERE alert_id = :id"""),
        {"uid": doctor.user_id, "id": alert_id},
    )
    _audit(db, request, doctor, alert, "ALERT_REVIEW_STARTED", "ACKNOWLEDGED -> UNDER_REVIEW")
    db.commit()
    return _out_one(db, alert_id, doctor.user_id, is_doctor)


@router.post("/{alert_id}/take", response_model=AlertOut)
def take_alert(
    alert_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Ele al: yalnızca hastaya atanmış doktor. Başkası "Gördüm" demiş olması gerekmez."""
    return _take(db, request, doctor, alert_id)


@router.post("/{alert_id}/review", response_model=AlertOut)
def review_alert(
    alert_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """/take ile aynı (eski ekranlar ve testler için)."""
    return _take(db, request, doctor, alert_id)


@router.post("/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: int,
    body: ResolveRequest,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Kapat: yalnızca atanmış doktor; aksiyon ve not zorunlu. Önce "Ele al" gerekir."""
    alert, is_doctor = _load_for_action(db, request, doctor, alert_id, doctor_only=True)
    current = alert["status"]
    if current != "UNDER_REVIEW":
        raise _conflict("ele alınmış (incelemede)", current)
    db.execute(
        text("""UPDATE Alerts SET status = 'RESOLVED', reviewed_by_user_id = :uid,
                reviewed_at = UTC_TIMESTAMP(), review_note = :note, resolution_action = :act
                WHERE alert_id = :id"""),
        {"uid": doctor.user_id, "id": alert_id, "note": body.review_note, "act": body.resolution_action},
    )
    _audit(db, request, doctor, alert, "ALERT_RESOLVED",
           f"UNDER_REVIEW -> RESOLVED ({body.resolution_action})")
    db.commit()
    return _out_one(db, alert_id, doctor.user_id, is_doctor)
