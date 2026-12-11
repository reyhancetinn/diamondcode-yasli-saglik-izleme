"""Yönetici: hesap onayı (DC-06).

GET  /api/admin/pending-users                -> onay bekleyen hesaplar
POST /api/admin/users/{user_id}/approve      -> hesabı aktifleştir
POST /api/admin/users/{user_id}/reject       -> kayıt talebini reddet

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
                   {REJECTED_CONDITION} AS is_rejected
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
            WHERE u.is_active = 0 AND NOT {REJECTED_CONDITION}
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

    reason = (body.reason or "").strip() if body else ""
    log_action(
        db, "ACCOUNT_REJECTED", "SUCCESS", user_id=admin.user_id, entity_type="Users", entity_id=user_id,
        ip_address=request.client.host if request.client else None,
        details=f"rol: {user['role_name']}" + (f"; gerekçe: {reason}" if reason else ""),
    )
    db.commit()
    return DecisionResult(user_id=user_id, is_active=False, message=f"{user['full_name']} kayıt talebi reddedildi.")
