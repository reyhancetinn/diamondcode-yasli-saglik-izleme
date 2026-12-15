"""Yönetici: hesap onayı (DC-06) ve hesap/rol yönetimi (FR-07).

GET  /api/admin/pending-users                -> onay bekleyen hesaplar
POST /api/admin/users/{user_id}/approve      -> hesabı aktifleştir
POST /api/admin/users/{user_id}/reject       -> kayıt talebini reddet
GET  /api/admin/users                        -> tüm hesaplar (durum ve rol)
POST /api/admin/users/{user_id}/suspend      -> hesabı askıya al
POST /api/admin/users/{user_id}/reactivate   -> askıdaki hesabı yeniden etkinleştir
POST /api/admin/users/{user_id}/role         -> rolü değiştir

FR-07 kuralları:
- Askıya alınan hesap pasif olur; açık oturumları bir sonraki istekte sonlanır (her istekte
  hesabın aktifliği veritabanından kontrol edilir) ve yeni giriş yapamaz.
- Yönetici kendi hesabını askıya alamaz ve kendi rolünü değiştiremez (sistemin yöneticisiz
  kalmaması için).
- Rol değişikliği: hedef rol hasta ise kişinin hasta bilgileri (doğum tarihi, boy), doktor ise
  ruhsat bilgileri kayıtlı olmalıdır; yoksa kişi o rolle yeniden kayıt olur. Aktif doktor veya
  bakıcı ataması olan kullanıcının rolü, atamalar sonlandırılmadan değiştirilemez.
- Tüm işlemler AuditLogs'a yazılır (ACCOUNT_SUSPENDED, ACCOUNT_REACTIVATED, ROLE_CHANGED).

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
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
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


class RoleChange(BaseModel):
    role: Literal["HASTA", "DOKTOR", "BAKICI", "YONETICI"]


class SuspendRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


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
    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = :id"), {"id": user_id})
    reason = (body.reason or "").strip() if body else ""
    log_action(
        db, "ACCOUNT_SUSPENDED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=_ip(request), details=f"rol: {user['role_name']}" + (f"; gerekçe: {reason}" if reason else ""),
    )
    db.commit()
    return DecisionResult(user_id=user_id, is_active=False, message=f"{user['full_name']} hesabı askıya alındı.")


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


_ROLE_TEXT = {"HASTA": "hasta", "DOKTOR": "doktor", "BAKICI": "bakıcı", "YONETICI": "yönetici"}


@router.post("/users/{user_id}/role", response_model=UserRow)
def change_role(
    user_id: int,
    body: RoleChange,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    _not_self(admin, user_id, "rolünü değiştiremezsiniz")
    user = _get_user(db, user_id)
    old = user["role_name"]
    if old == body.role:
        raise HTTPException(status.HTTP_409_CONFLICT, "Kullanıcının rolü zaten bu.")

    # Eski rolden kalan aktif atamalar varken rol değişmez (erişim karışmasın).
    if old in ("DOKTOR", "BAKICI"):
        active = db.execute(
            text("SELECT COUNT(*) FROM PatientAssignments WHERE assignee_user_id = :id AND status = 'ACTIVE'"),
            {"id": user_id},
        ).scalar()
        if active:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Kullanıcının {active} aktif ataması var. Rol değiştirmeden önce atamaları sonlandırın.",
            )
    if old == "HASTA":
        active = db.execute(
            text(
                "SELECT COUNT(*) FROM PatientAssignments pa JOIN Patients p ON p.patient_id = pa.patient_id "
                "WHERE p.user_id = :id AND pa.status = 'ACTIVE'"
            ),
            {"id": user_id},
        ).scalar()
        if active:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Hastanın {active} aktif doktor/bakıcı ataması var. Rol değiştirmeden önce atamaları sonlandırın.",
            )
    # Hedef rolün zorunlu bilgileri kayıtlı mı?
    if body.role == "HASTA" and not db.execute(
        text("SELECT 1 FROM Patients WHERE user_id = :id"), {"id": user_id}
    ).first():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bu kişinin hasta bilgileri (doğum tarihi, boy, KVKK onayı) yok. Hasta olarak yeniden kayıt olmalıdır.",
        )
    if body.role == "DOKTOR" and not db.execute(
        text("SELECT 1 FROM Doctors WHERE user_id = :id"), {"id": user_id}
    ).first():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bu kişinin ruhsat bilgileri yok. Doktor olarak yeniden kayıt olmalıdır (FR-09).",
        )

    db.execute(
        text("UPDATE Users SET role_id = (SELECT role_id FROM Roles WHERE role_name = :r) WHERE user_id = :id"),
        {"r": body.role, "id": user_id},
    )
    log_action(
        db, "ROLE_CHANGED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=_ip(request), details=f"{old} -> {body.role}",
    )
    db.commit()
    return next(r for r in list_users(admin, db) if r.user_id == user_id)
