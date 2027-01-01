"""Bakıcı izinleri (E1, E2 · FR-11, FR-12, BR-24).

Hasta tarafı (yalnızca HASTA):
    GET   /api/caregivers/search?email=               -> bakıcıyı e-postayla bul
    GET   /api/patients/me/caregivers                 -> verdiğim izinler (Bakıcılarım ekranı)
    POST  /api/patients/me/caregivers                 -> bakıcıya izin ver
    PATCH /api/caregiverassignments/{assignment_id}   -> izinleri değiştir
    POST  /api/caregiverassignments/{assignment_id}/revoke -> izni geri al (ENDED)

Bakıcı tarafı (yalnızca BAKICI):
    GET   /api/caregiver/patients                     -> baktığım hastalar ve izinlerim

Kurallar (Diamond Code, Toplantı 1, karar 5 ve 6):
- Bakıcı kendi hesabını açar, yönetici onaylar; hasta onu e-posta adresiyle bulur.
  Davet kodu yoktur. Aramada yalnızca AKTİF ve BAKICI rolündeki hesaplar çıkar.
- 4 izin vardır (ölçüm görme, laboratuvar görme, uyarı alma, ölçüm girme)
  ve hepsi varsayılan olarak KAPALIDIR.
- Hasta yalnızca KENDİ bakıcı izinlerini yönetir. Doktor atamasına dokunamaz;
  başka hastanın atamasına dokunmak 403'tür ve AuditLogs'a ACCESS_DENIED yazılır.
- Geri alınan izin silinmez: status = ENDED, end_date dolar (geçmiş korunur, BR-23).
- Bakıcı yanıtında yalnızca kendi izin bilgisi ve hasta adı vardır (FR-42);
  sağlık verisi bu uç noktalardan dönmez.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CAREGIVER_PERMISSIONS, CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(tags=["caregivers"])

NOT_FOUND_MSG = "Bu e-posta ile kayıtlı, onaylanmış bir bakıcı hesabı bulunamadı."


# ----------------------------------------------------------------- şemalar
class CaregiverFound(BaseModel):
    user_id: int
    full_name: str
    email: str


class Permissions(BaseModel):
    """Dört bakıcı izni. Hepsi varsayılan olarak kapalıdır (BR-24)."""

    can_view_readings: bool = False
    can_view_labs: bool = False
    can_receive_alerts: bool = False
    can_enter_readings: bool = False


class GrantRequest(Permissions):
    # Kaldırılmış veya tanımsız izinleri sessizce kabul etme.
    model_config = ConfigDict(extra="forbid")

    caregiver_user_id: int


class PermissionsPatch(BaseModel):
    """Yalnızca gönderilen izinler değişir; en az biri gönderilmelidir."""

    model_config = ConfigDict(extra="forbid")

    can_view_readings: bool | None = None
    can_view_labs: bool | None = None
    can_receive_alerts: bool | None = None
    can_enter_readings: bool | None = None


class CaregiverAssignment(Permissions):
    assignment_id: int
    caregiver_user_id: int
    caregiver_name: str
    caregiver_email: str
    status: str
    start_date: date
    end_date: date | None


class CaregiverPatient(Permissions):
    assignment_id: int
    patient_id: int
    patient_name: str
    start_date: date


# ----------------------------------------------------------------- yardımcılar
def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def _my_patient_id(db: Session, user_id: int) -> int:
    row = db.execute(text("SELECT patient_id FROM Patients WHERE user_id = :u"), {"u": user_id}).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hasta profiliniz bulunamadı.")
    return int(row[0])


_ASSIGNMENT_SELECT = f"""
    SELECT pa.assignment_id, pa.assignee_user_id AS caregiver_user_id,
           u.full_name AS caregiver_name, u.email AS caregiver_email,
           pa.status, pa.start_date, pa.end_date,
           {", ".join("pa." + p for p in CAREGIVER_PERMISSIONS)}
    FROM PatientAssignments pa
    JOIN Users u ON u.user_id = pa.assignee_user_id
"""


def _load_assignment(db: Session, assignment_id: int) -> CaregiverAssignment:
    row = db.execute(
        text(_ASSIGNMENT_SELECT + " WHERE pa.assignment_id = :id"), {"id": assignment_id}
    ).mappings().first()
    return CaregiverAssignment(**row)


def _own_assignment(db: Session, request: Request, user: CurrentUser, assignment_id: int, what: str):
    """Atamayı döner. Yoksa 404; bu hastanın bakıcı atamasıysa değilse 403 (+ denetim kaydı)."""
    mine = _my_patient_id(db, user.user_id)
    row = db.execute(
        text(
            "SELECT assignment_id, patient_id, assignment_type, status "
            "FROM PatientAssignments WHERE assignment_id = :id"
        ),
        {"id": assignment_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "İzin kaydı bulunamadı.")
    if row["patient_id"] != mine or row["assignment_type"] != "CAREGIVER":
        log_action(
            db, "ACCESS_DENIED", "DENIED", user_id=user.user_id, patient_id=row["patient_id"],
            entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
            details=f"{request.method} {request.url.path} ({what}; rol: {user.role})",
        )
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu izin kaydı üzerinde işlem yapma yetkiniz yok.")
    return row, mine


def _perm_summary(perms: dict) -> str:
    on = [name for name in CAREGIVER_PERMISSIONS if perms.get(name)]
    return "izinler: " + (", ".join(on) if on else "hiçbiri")  # sağlık verisi yazılmaz (BR-31)


# ----------------------------------------------------------------- hasta uç noktaları
@router.get("/caregivers/search", response_model=CaregiverFound)
def search_caregiver(
    email: str = Query(min_length=3, max_length=150),
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    """E-postayla (tam eşleşme) aktif bakıcı arar. Doktor/hasta/yönetici ve pasif hesaplar bulunmaz."""
    email = email.strip().lower()
    if "@" not in email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Geçerli bir e-posta adresi girin.")
    row = db.execute(
        text(
            """
            SELECT u.user_id, u.full_name, u.email
            FROM Users u JOIN Roles r ON r.role_id = u.role_id
            WHERE u.email = :email AND u.is_active = 1 AND r.role_name = 'BAKICI'
            """
        ),
        {"email": email},
    ).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_MSG)
    return CaregiverFound(**row)


@router.get("/patients/me/caregivers", response_model=list[CaregiverAssignment])
def list_my_caregivers(
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    """Hastanın verdiği bakıcı izinleri: önce aktifler, sonra geri alınanlar (geçmiş)."""
    pid = _my_patient_id(db, user.user_id)
    rows = db.execute(
        text(
            _ASSIGNMENT_SELECT
            + " WHERE pa.patient_id = :pid AND pa.assignment_type = 'CAREGIVER'"
            + " ORDER BY (pa.status = 'ACTIVE') DESC, pa.start_date DESC, pa.assignment_id DESC"
        ),
        {"pid": pid},
    ).mappings().all()
    return [CaregiverAssignment(**r) for r in rows]


@router.post("/patients/me/caregivers", response_model=CaregiverAssignment, status_code=status.HTTP_201_CREATED)
def grant_caregiver(
    body: GrantRequest,
    request: Request,
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    pid = _my_patient_id(db, user.user_id)

    caregiver = db.execute(
        text(
            """
            SELECT u.user_id FROM Users u JOIN Roles r ON r.role_id = u.role_id
            WHERE u.user_id = :id AND u.is_active = 1 AND r.role_name = 'BAKICI'
            """
        ),
        {"id": body.caregiver_user_id},
    ).first()
    if caregiver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_MSG)

    existing = db.execute(
        text(
            "SELECT assignment_id, status, start_date FROM PatientAssignments "
            "WHERE patient_id = :pid AND assignee_user_id = :cid AND assignment_type = 'CAREGIVER' "
            "ORDER BY assignment_id DESC"
        ),
        {"pid": pid, "cid": body.caregiver_user_id},
    ).mappings().all()
    if any(r["status"] == "ACTIVE" for r in existing):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bu bakıcıya zaten izin verdiniz. İzinleri değiştirmek için listeden düzenleyin.",
        )

    today = _today_utc()
    perms = {p: bool(getattr(body, p)) for p in CAREGIVER_PERMISSIONS}
    same_day = next((r for r in existing if r["start_date"] == today), None)
    if same_day is not None:
        # Aynı gün geri alınıp yeniden verilirse (benzersizlik kısıtı: aynı başlangıç tarihi)
        # eski kayıt yeniden etkinleştirilir; yeni satır açılamaz.
        assignment_id = int(same_day["assignment_id"])
        db.execute(
            text(
                "UPDATE PatientAssignments SET status = 'ACTIVE', end_date = NULL, can_view_ecg = 0, granted_by_user_id = :g, "
                + ", ".join(f"{p} = :{p}" for p in CAREGIVER_PERMISSIONS)
                + " WHERE assignment_id = :id"
            ),
            {"g": user.user_id, "id": assignment_id, **perms},
        )
    else:
        result = db.execute(
            text(
                "INSERT INTO PatientAssignments (patient_id, assignee_user_id, granted_by_user_id, "
                "assignment_type, status, start_date, "
                + ", ".join(CAREGIVER_PERMISSIONS)
                + ") VALUES (:pid, :cid, :g, 'CAREGIVER', 'ACTIVE', :sd, "
                + ", ".join(f":{p}" for p in CAREGIVER_PERMISSIONS)
                + ")"
            ),
            {"pid": pid, "cid": body.caregiver_user_id, "g": user.user_id, "sd": today, **perms},
        )
        assignment_id = int(result.lastrowid)

    log_action(
        db, "CAREGIVER_GRANT", "SUCCESS", user_id=user.user_id, patient_id=pid,
        entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
        details=_perm_summary(perms),
    )
    db.commit()
    return _load_assignment(db, assignment_id)


@router.patch("/caregiverassignments/{assignment_id}", response_model=CaregiverAssignment)
def update_caregiver_permissions(
    assignment_id: int,
    body: PermissionsPatch,
    request: Request,
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    row, pid = _own_assignment(db, request, user, assignment_id, "bakıcı izni değiştirme")
    changes = {p: getattr(body, p) for p in CAREGIVER_PERMISSIONS if getattr(body, p) is not None}
    if not changes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Değiştirilecek en az bir izin gönderin.")
    if row["status"] != "ACTIVE":
        raise HTTPException(status.HTTP_409_CONFLICT, "Geri alınmış bir iznin ayarları değiştirilemez.")

    db.execute(
        text(
            "UPDATE PatientAssignments SET can_view_ecg = 0, "
            + ", ".join(f"{p} = :{p}" for p in changes)
            + " WHERE assignment_id = :id"
        ),
        {"id": assignment_id, **changes},
    )
    log_action(
        db, "CAREGIVER_UPDATE", "SUCCESS", user_id=user.user_id, patient_id=pid,
        entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
        details=_perm_summary(changes).replace("izinler:", "açılan/değişen izinler:"),
    )
    db.commit()
    return _load_assignment(db, assignment_id)


@router.post("/caregiverassignments/{assignment_id}/revoke", response_model=CaregiverAssignment)
def revoke_caregiver(
    assignment_id: int,
    request: Request,
    user: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    row, pid = _own_assignment(db, request, user, assignment_id, "bakıcı izni geri alma")
    if row["status"] != "ACTIVE":
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu izin zaten geri alınmış.")

    # GREATEST: şema CHECK'i (end_date >= start_date) hiçbir saat/tarih durumunda bozulmasın.
    db.execute(
        text(
            "UPDATE PatientAssignments SET status = 'ENDED', end_date = GREATEST(start_date, :today) "
            "WHERE assignment_id = :id"
        ),
        {"id": assignment_id, "today": _today_utc()},
    )
    log_action(
        db, "CAREGIVER_REVOKE", "SUCCESS", user_id=user.user_id, patient_id=pid,
        entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
    )
    db.commit()
    return _load_assignment(db, assignment_id)

# ----------------------------------------------------------------- bakıcı uç noktası
class PanelDoctor(BaseModel):
    name: str
    specialty: str | None


class PanelSummary(BaseModel):
    open_count: int
    urgent_count: int
    doctors: list[PanelDoctor]
    patient_phone: str | None


class PanelPatient(CaregiverPatient):
    summary: PanelSummary | None = None


@router.get("/caregiver/patients", response_model=list[PanelPatient], response_model_exclude_none=True)
def list_caregiver_patients(
    panel: bool = False,
    user: CurrentUser = Depends(require_role(Role.BAKICI)),
    db: Session = Depends(get_db),
):
    """Varsayılan liste değişmez. Panel özeti yalnızca uyarı izni verilen kartlara eklenir."""
    rows = db.execute(
        text(
            f"""
            SELECT pa.assignment_id, pa.patient_id, hu.full_name AS patient_name, pa.start_date,
                   {", ".join("pa." + p for p in CAREGIVER_PERMISSIONS)},
                   CASE WHEN :panel AND pa.can_receive_alerts THEN
                       (SELECT COUNT(*) FROM Alerts a
                        WHERE a.patient_id = pa.patient_id AND a.status <> 'RESOLVED')
                   END AS open_count,
                   CASE WHEN :panel AND pa.can_receive_alerts THEN
                       (SELECT COUNT(*) FROM Alerts a
                        WHERE a.patient_id = pa.patient_id AND a.status <> 'RESOLVED'
                          AND a.severity = 'URGENT')
                   END AS urgent_count,
                   CASE WHEN :panel AND pa.can_receive_alerts THEN hu.phone END AS patient_phone,
                   du.full_name AS doctor_name, d.specialty
            FROM PatientAssignments pa
            JOIN Patients p ON p.patient_id = pa.patient_id
            JOIN Users hu ON hu.user_id = p.user_id
            LEFT JOIN PatientAssignments da ON :panel AND pa.can_receive_alerts
                AND da.patient_id = pa.patient_id AND da.assignment_type = 'DOCTOR'
                AND da.status = 'ACTIVE'
            LEFT JOIN Users du ON du.user_id = da.assignee_user_id AND du.is_active = 1
                AND du.role_id = (SELECT role_id FROM Roles WHERE role_name = 'DOKTOR')
            LEFT JOIN Doctors d ON d.user_id = du.user_id
            WHERE pa.assignee_user_id = :uid AND pa.assignment_type = 'CAREGIVER' AND pa.status = 'ACTIVE'
            ORDER BY hu.full_name, pa.assignment_id, da.start_date DESC, da.assignment_id DESC
            """
        ),
        {"uid": user.user_id, "panel": panel},
    ).mappings().all()

    # Eski kayıtlarda birden çok aktif doktor olabilir. Hasta kartını çoğaltma.
    cards: dict[int, PanelPatient] = {}
    for row in rows:
        key = row["assignment_id"]
        if key not in cards:
            card = PanelPatient(**row)
            if panel and card.can_receive_alerts:
                card.summary = PanelSummary(
                    open_count=row["open_count"], urgent_count=row["urgent_count"], doctors=[],
                    patient_phone=row["patient_phone"] if row["open_count"] else None,
                )
            cards[key] = card
        summary = cards[key].summary
        if summary is not None and row["doctor_name"]:
            summary.doctors.append(PanelDoctor(name=row["doctor_name"], specialty=row["specialty"]))
    return list(cards.values())
