"""Yönetici: hesap onayı (DC-06) ve hesap/rol yönetimi (FR-07).

GET  /api/admin/pending-users                -> onay bekleyen hesaplar
POST /api/admin/users/{user_id}/approve      -> hesabı aktifleştir
POST /api/admin/users/{user_id}/reject       -> kayıt talebini reddet
GET  /api/admin/users                        -> tüm hesaplar (durum ve rol)
POST /api/admin/users/{user_id}/suspend      -> hesabı askıya al
POST /api/admin/users/{user_id}/reactivate   -> askıdaki hesabı yeniden etkinleştir
POST /api/admin/users/{user_id}/reset-link   -> şifresini unutan kullanıcı için tek kullanımlık
                                                sıfırlama bağlantısı oluştur (CR-07)

FR-07 kuralları:
- Askıya alınan hesap pasif olur; açık oturumları bir sonraki istekte sonlanır (her istekte
  hesabın aktifliği veritabanından kontrol edilir) ve yeni giriş yapamaz.
- Yönetici kendi hesabını askıya alamaz (sistemin yöneticisiz kalmaması için).
- CR-07: Rol değiştirme kaldırıldı (gerçek hayatta kişinin rolü değişmez; farklı rol için
  yeniden kayıt olunur).
- CR-07: Aktif hastası olan doktor askıya alınırken hastaları başka bir aktif doktora devredilir;
  devredilecek doktor seçilmezse askıya alma yapılmaz (409, hasta sayısıyla).
- CR-07: Şifresini unutan kullanıcı için yönetici tek kullanımlık sıfırlama bağlantısı oluşturur
  (ADMIN_RESET_LINK_HOURS saat geçerli). Yönetici şifreyi görmez ve belirlemez; bağlantıyı
  kullanıcıya iletir.
- Tüm işlemler AuditLogs'a yazılır (ACCOUNT_SUSPENDED, ACCOUNT_REACTIVATED, PATIENTS_TRANSFERRED,
  PASSWORD_RESET_LINK_CREATED).

Kurallar:
- Yalnızca YONETICI (BR-26). Diğer roller 403 alır ve AuditLogs'a yazılır.
- Yeni kayıtlar pasif açılır (FR-01); rol bir taleptir, yönetici onayda doğrular
  (Toplantı 1, karar 3). Bu yüzden listede talep edilen rol ve doktorun ruhsat
  bilgileri gösterilir.
- Reddedilen hesap silinmez (denetim kayıtları ona bağlıdır), pasif kalır ve
  AuditLogs'a ACCOUNT_REJECTED olarak işlenir; bekleyenler listesinde görünmez.
- Yönetici sağlık verisi görmez (BR-27): listede ölçüm, tanı vb. yoktur.
"""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.core.config import settings
from app.core.security import create_reset_token
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/admin", tags=["admin"])

# Reddedilmiş hesap: pasif ve AuditLogs'ta ACCOUNT_REJECTED kaydı olan hesap.
REJECTED_CONDITION = """
    EXISTS (SELECT 1 FROM AuditLogs a
            WHERE a.entity_type = 'Users' AND a.entity_id = u.user_id
              AND a.action_type = 'ACCOUNT_REJECTED')
"""


# Askıdaki hesap: pasif ve AuditLogs'ta ACCOUNT_SUSPENDED kaydı olan hesap
# (yeniden etkinleştirilince is_active = 1 olur).
SUSPENDED_CONDITION = """
    EXISTS (SELECT 1 FROM AuditLogs s
            WHERE s.entity_type = 'Users' AND s.entity_id = u.user_id
              AND s.action_type = 'ACCOUNT_SUSPENDED')
"""
# Onay bekleyen: pasif, reddedilmemiş ve askıya alınmamış hesap.
PENDING_CONDITION = f"(u.is_active = 0 AND NOT {REJECTED_CONDITION} AND NOT {SUSPENDED_CONDITION})"


class PendingUser(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone: str | None
    requested_role: str
    created_at: datetime
    license_no: str | None = None
    specialty: str | None = None
    institution: str | None = None


class DecisionResult(BaseModel):
    user_id: int
    is_active: bool
    message: str


class RejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


def _get_user(db: Session, user_id: int):
    row = db.execute(
        text(
            f"""
            SELECT u.user_id, u.full_name, u.is_active, r.role_name,
                   {REJECTED_CONDITION} AS is_rejected,
                   (u.is_active = 0 AND {SUSPENDED_CONDITION}) AS is_suspended
            FROM Users u JOIN Roles r ON r.role_id = u.role_id
            WHERE u.user_id = :id
            """
        ),
        {"id": user_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kullanıcı bulunamadı.")
    return row


@router.get("/pending-users", response_model=list[PendingUser])
def list_pending_users(
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Onay bekleyen (pasif ve reddedilmemiş) hesaplar, en eski kayıt önce."""
    rows = db.execute(
        text(
            f"""
            SELECT u.user_id, u.full_name, u.email, u.phone, r.role_name AS requested_role, u.created_at,
                   d.license_no, d.specialty, d.institution
            FROM Users u
            JOIN Roles r ON r.role_id = u.role_id
            LEFT JOIN Doctors d ON d.user_id = u.user_id
            WHERE {PENDING_CONDITION}
            ORDER BY u.created_at, u.user_id
            """
        )
    ).mappings().all()
    return [PendingUser(**r) for r in rows]


@router.post("/users/{user_id}/approve", response_model=DecisionResult)
def approve_user(
    user_id: int,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    if user["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu hesap zaten aktif.")
    if user["is_rejected"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu kayıt talebi daha önce reddedildi.")
    if user["is_suspended"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu hesap askıya alınmış; yeniden etkinleştirin.")

    db.execute(text("UPDATE Users SET is_active = 1 WHERE user_id = :id"), {"id": user_id})
    log_action(
        db, "ACCOUNT_APPROVED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=request.client.host if request.client else None, details=f"rol: {user['role_name']}",
    )
    db.commit()
    return DecisionResult(user_id=user_id, is_active=True, message=f"{user['full_name']} hesabı onaylandı.")


@router.post("/users/{user_id}/reject", response_model=DecisionResult)
def reject_user(
    user_id: int,
    request: Request,
    body: RejectRequest | None = None,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    if user["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aktif bir hesabın kayıt talebi reddedilemez.")
    if user["is_rejected"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu kayıt talebi zaten reddedildi.")
    if user["is_suspended"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Askıdaki bir hesabın kayıt talebi reddedilemez.")

    reason = (body.reason or "").strip() if body else ""
    log_action(
        db, "ACCOUNT_REJECTED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=request.client.host if request.client else None,
        details=f"rol: {user['role_name']}" + (f"; gerekçe: {reason}" if reason else ""),
    )
    db.commit()
    return DecisionResult(user_id=user_id, is_active=False, message=f"{user['full_name']} kayıt talebi reddedildi.")


# ---------------------------------------------------------------- hesap ve rol yönetimi (FR-07)
AccountStatus = Literal["ACTIVE", "PENDING", "SUSPENDED", "REJECTED"]


class UserRow(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: str
    status: AccountStatus
    created_at: datetime
    last_login_at: datetime | None


class SuspendRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=200)
    # CR-07: askıya alınan doktorun aktif hastaları bu doktora devredilir.
    transfer_to_user_id: int | None = None


class ResetLinkOut(BaseModel):
    user_id: int
    link: str
    valid_hours: int
    message: str


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _not_self(admin: CurrentUser, user_id: int, what: str) -> None:
    if admin.user_id == user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Kendi hesabınızın {what}.")


@router.get("/users", response_model=list[UserRow])
def list_users(
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Tüm hesaplar. Sağlık verisi içermez (BR-27)."""
    rows = db.execute(
        text(
            f"""
            SELECT u.user_id, u.full_name, u.email, r.role_name AS role, u.created_at, u.last_login_at,
                   CASE
                     WHEN u.is_active = 1 THEN 'ACTIVE'
                     WHEN {SUSPENDED_CONDITION} THEN 'SUSPENDED'
                     WHEN {REJECTED_CONDITION} THEN 'REJECTED'
                     ELSE 'PENDING'
                   END AS status
            FROM Users u JOIN Roles r ON r.role_id = u.role_id
            ORDER BY u.full_name, u.user_id
            """
        )
    ).mappings().all()
    return [UserRow(**r) for r in rows]


@router.post("/users/{user_id}/suspend", response_model=DecisionResult)
def suspend_user(
    user_id: int,
    request: Request,
    body: SuspendRequest | None = None,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    _not_self(admin, user_id, "askıya alınması mümkün değil")
    user = _get_user(db, user_id)
    if not user["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Yalnızca aktif bir hesap askıya alınabilir.")

    transferred = 0
    if user["role_name"] == Role.DOKTOR:
        transferred = _transfer_doctor_patients(db, request, admin, user, body.transfer_to_user_id if body else None)

    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = :id"), {"id": user_id})
    reason = (body.reason or "").strip() if body else ""
    log_action(
        db, "ACCOUNT_SUSPENDED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=_ip(request), details=f"rol: {user['role_name']}" + (f"; gerekçe: {reason}" if reason else ""),
    )
    db.commit()
    message = f"{user['full_name']} hesabı askıya alındı."
    if transferred:
        message += f" {transferred} hasta yeni doktoruna devredildi."
    return DecisionResult(user_id=user_id, is_active=False, message=message)


def _active_patient_ids(db: Session, doctor_id: int) -> list[int]:
    return list(
        db.execute(
            text(
                "SELECT patient_id FROM PatientAssignments WHERE assignee_user_id = :d "
                "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE' FOR UPDATE"
            ),
            {"d": doctor_id},
        ).scalars()
    )


def _transfer_doctor_patients(db: Session, request: Request, admin: CurrentUser, doctor, target_id: int | None) -> int:
    """CR-07: askıya alınan doktorun aktif hastalarını başka bir aktif doktora devreder.

    Eski atama ENDED olur; yeni doktorla aktif atama açılır (aynı gün eski bir kayıt varsa
    yeniden etkinleştirilir, zaten aktifse dokunulmaz). Hastası yoksa hiçbir şey yapılmaz.
    """
    patient_ids = _active_patient_ids(db, doctor["user_id"])
    if not patient_ids:
        return 0
    if target_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Bu doktorun {len(patient_ids)} aktif hastası var. Askıya almadan önce hastaların "
            "devredileceği doktoru seçin.",
        )
    if target_id == doctor["user_id"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Hastalar aynı doktora devredilemez.")
    target = db.execute(
        text("SELECT u.user_id, u.full_name, u.is_active, r.role_name FROM Users u "
             "JOIN Roles r ON r.role_id = u.role_id WHERE u.user_id = :id"),
        {"id": target_id},
    ).mappings().first()
    if target is None or target["role_name"] != Role.DOKTOR:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Devredilecek kişi bir doktor değil.")
    if not target["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Devredilecek doktorun hesabı aktif değil.")

    db.execute(
        text("UPDATE PatientAssignments SET status = 'ENDED', end_date = UTC_DATE() "
             "WHERE assignee_user_id = :d AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"),
        {"d": doctor["user_id"]},
    )
    for pid in patient_ids:
        existing = db.execute(
            text("SELECT assignment_id, status FROM PatientAssignments WHERE patient_id = :p "
                 "AND assignee_user_id = :t AND assignment_type = 'DOCTOR' "
                 "AND (status = 'ACTIVE' OR start_date = UTC_DATE()) ORDER BY status = 'ACTIVE' DESC LIMIT 1"),
            {"p": pid, "t": target_id},
        ).mappings().first()
        if existing and existing["status"] == "ACTIVE":
            continue
        if existing:
            db.execute(
                text("UPDATE PatientAssignments SET status = 'ACTIVE', end_date = NULL, "
                     "granted_by_user_id = :a WHERE assignment_id = :id"),
                {"a": admin.user_id, "id": existing["assignment_id"]},
            )
        else:
            db.execute(
                text(
                    """
                    INSERT INTO PatientAssignments
                        (patient_id, assignee_user_id, granted_by_user_id, assignment_type,
                         can_view_readings, can_view_ecg, can_view_labs, can_receive_alerts,
                         can_enter_readings, status, start_date)
                    VALUES (:p, :t, :a, 'DOCTOR', 1, 1, 1, 1, 0, 'ACTIVE', UTC_DATE())
                    """
                ),
                {"p": pid, "t": target_id, "a": admin.user_id},
            )
        log_action(
            db, "ASSIGNMENT_CREATED", "SUCCESS", user_id=admin.user_id, patient_id=pid,
            entity_type="PatientAssignments", ip_address=_ip(request),
            details=f"devir: doktor {doctor['user_id']} -> {target_id}",
        )
    _release_reviews(db, request, admin, doctor["user_id"], patient_ids)
    log_action(
        db, "PATIENTS_TRANSFERRED", "SUCCESS", user_id=admin.user_id, entity_type="Users",
        entity_id=doctor["user_id"], ip_address=_ip(request),
        details=f"{len(patient_ids)} hasta -> doktor {target_id}",
    )
    return len(patient_ids)


def _release_reviews(db: Session, request: Request, admin: CurrentUser, doctor_id: int, patient_ids: list[int]) -> None:
    """Devredilen hastaların, askıya alınan doktorun "Ele al" dediği (UNDER_REVIEW) uyarıları
    ACKNOWLEDGED'a geri alınır ve incelemeyi yapan bilgisi boşaltılır. Böylece uyarı yeni doktorun
    rozetine "ele alınmayı bekliyor" olarak düşer; askıya alınan doktorda sahipsiz kalmaz
    (Nisa'nın #57 incelemesi; #64'teki doktor değişikliği çözümüyle aynı yaklaşım).
    Denetim kaydına sağlık verisi yazılmaz.
    """
    rows = db.execute(
        text("SELECT alert_id, patient_id FROM Alerts WHERE status = 'UNDER_REVIEW' "
             "AND reviewed_by_user_id = :d AND patient_id IN :pids FOR UPDATE")
        .bindparams(bindparam("pids", expanding=True)),
        {"d": doctor_id, "pids": patient_ids},
    ).mappings().all()
    for r in rows:
        db.execute(
            text("UPDATE Alerts SET status = 'ACKNOWLEDGED', reviewed_by_user_id = NULL, reviewed_at = NULL "
                 "WHERE alert_id = :a"),
            {"a": r["alert_id"]},
        )
        log_action(
            db, "ALERT_REVIEW_RELEASED", "SUCCESS", user_id=admin.user_id, patient_id=r["patient_id"],
            entity_type="Alerts", entity_id=r["alert_id"], ip_address=_ip(request),
            details=f"sorumlu doktor değişti (doktor {doctor_id} askıya alındı)",
        )


@router.get("/users/{user_id}/active-patient-count")
def doctor_active_patient_count(
    user_id: int,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Askıya alma ekranı için: doktorun kaç aktif hastası var (sayı; sağlık verisi yok, BR-27)."""
    _get_user(db, user_id)
    count = db.execute(
        text("SELECT COUNT(*) FROM PatientAssignments WHERE assignee_user_id = :d "
             "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"),
        {"d": user_id},
    ).scalar()
    return {"user_id": user_id, "active_patients": int(count or 0)}


@router.post("/users/{user_id}/reset-link", response_model=ResetLinkOut)
def create_reset_link(
    user_id: int,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """CR-07: şifresini unutan kullanıcı için tek kullanımlık sıfırlama bağlantısı.

    Bağlantı kullanılınca veya şifre başka yoldan değişince geçersizleşir (FR-04 parmak izi).
    Yönetici şifreyi görmez ve belirlemez.
    """
    _not_self(admin, user_id, "şifresini buradan sıfırlayamazsınız; Profil'den değiştirin")
    user = _get_user(db, user_id)
    if not user["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Yalnızca aktif bir hesap için bağlantı oluşturulabilir.")
    password_hash = db.execute(
        text("SELECT password_hash FROM Users WHERE user_id = :id"), {"id": user_id}
    ).scalar()
    hours = settings.ADMIN_RESET_LINK_HOURS
    token = create_reset_token(user_id, password_hash, minutes=hours * 60)
    log_action(
        db, "PASSWORD_RESET_LINK_CREATED", "SUCCESS", user_id=admin.user_id, entity_type="Users",
        entity_id=user_id, ip_address=_ip(request),
    )
    db.commit()
    return ResetLinkOut(
        user_id=user_id,
        link=f"{settings.FRONTEND_ORIGIN}/sifre-sifirla?token={token}",
        valid_hours=hours,
        message=f"Bağlantı {hours} saat geçerli ve tek kullanımlıktır. {user['full_name']} kişisine güvenli bir yolla iletin.",
    )


@router.post("/users/{user_id}/reactivate", response_model=DecisionResult)
def reactivate_user(
    user_id: int,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    user = _get_user(db, user_id)
    if not user["is_suspended"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Yalnızca askıya alınmış bir hesap yeniden etkinleştirilebilir.")
    db.execute(
        text("UPDATE Users SET is_active = 1, failed_login_count = 0, locked_until = NULL WHERE user_id = :id"),
        {"id": user_id},
    )
    log_action(
        db, "ACCOUNT_REACTIVATED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=_ip(request), details=f"rol: {user['role_name']}",
    )
    db.commit()
    return DecisionResult(user_id=user_id, is_active=True, message=f"{user['full_name']} hesabı yeniden etkinleştirildi.")
