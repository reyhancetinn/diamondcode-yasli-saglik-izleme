"""Yönetici paneli (B3 · FR-43, BR-27).

GET /api/admin/dashboard  -> yönetici ana ekranındaki sayılar

Diamond Code kararı (Toplantı 1, karar 13): panelde YALNIZCA şunlar bulunur:
  - role göre aktif kullanıcı sayıları
  - onay bekleyen hesap sayısı
  - başarısız giriş denemeleri (sayı + son denemeler)
  - yedek durumu
Uyarı sayısı ve hiçbir sağlık verisi (ölçüm, laboratuvar, EKG, uyarı) bu uç noktadan DÖNMEZ.

Tanımlar:
- "Onay bekleyen": pasif (is_active = 0) ve reddedilmemiş hesap (admin_users.py ile aynı koşul).
- "Başarısız giriş": AuditLogs'ta action_type = LOGIN ve sonucu FAILURE (hatalı şifre / bilinmeyen
  e-posta) ya da DENIED (kilitli veya onaysız hesap) olan kayıtlar.
- Yedek durumu: MVP'de otomatik yedek sistemi yoktur; Diamond Code "basit alan veya sabit bilgi
  yeterli" dedi. Gerçek yedek alınmadığı için tarih UYDURULMAZ, durum açıkça yazılır.
"""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.admin_users import REJECTED_CONDITION
from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db

router = APIRouter(prefix="/admin", tags=["admin"])

RECENT_FAILED_LIMIT = 10
ROLE_ORDER = (Role.HASTA, Role.DOKTOR, Role.BAKICI, Role.YONETICI)

# MVP'de sabit bilgi (bkz. modül açıklaması). Gerçek yedekleme eklenirse yalnızca burası değişir.
BACKUP_INFO = {
    "status": "NOT_CONFIGURED",
    "last_backup_at": None,
    "note": "Bu sürümde otomatik yedekleme yoktur (sonraki aşama). Yedek bilgisi sabit olarak gösterilir.",
}


class FailedLogin(BaseModel):
    occurred_at: datetime
    email: str | None      # hesap bilinmiyorsa (var olmayan e-posta) boş
    outcome: str           # FAILURE | DENIED
    reason: str | None
    ip_address: str | None


class BackupStatus(BaseModel):
    status: str
    last_backup_at: datetime | None
    note: str


class AdminDashboard(BaseModel):
    users_by_role: dict[str, int]
    total_active_users: int
    pending_accounts: int
    failed_logins_24h: int
    recent_failed_logins: list[FailedLogin]
    backup: BackupStatus


@router.get("/dashboard", response_model=AdminDashboard)
def admin_dashboard(
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    role_rows = db.execute(
        text(
            """
            SELECT r.role_name, COUNT(u.user_id) AS n
            FROM Roles r LEFT JOIN Users u ON u.role_id = r.role_id AND u.is_active = 1
            GROUP BY r.role_name
            """
        )
    ).all()
    by_role = {name: int(n) for name, n in role_rows}
    users_by_role = {role: by_role.get(role, 0) for role in ROLE_ORDER}

    pending = db.execute(
        text(f"SELECT COUNT(*) FROM Users u WHERE u.is_active = 0 AND NOT {REJECTED_CONDITION}")
    ).scalar()

    failed_24h = db.execute(
        text(
            """
            SELECT COUNT(*) FROM AuditLogs
            WHERE action_type = 'LOGIN' AND outcome IN ('FAILURE', 'DENIED')
              AND occurred_at >= UTC_TIMESTAMP() - INTERVAL 24 HOUR
            """
        )
    ).scalar()

    recent = db.execute(
        text(
            """
            SELECT a.occurred_at, u.email, a.outcome, a.details AS reason, a.ip_address
            FROM AuditLogs a LEFT JOIN Users u ON u.user_id = a.user_id
            WHERE a.action_type = 'LOGIN' AND a.outcome IN ('FAILURE', 'DENIED')
            ORDER BY a.occurred_at DESC, a.log_id DESC
            LIMIT :n
            """
        ),
        {"n": RECENT_FAILED_LIMIT},
    ).mappings().all()

    return AdminDashboard(
        users_by_role=users_by_role,
        total_active_users=sum(users_by_role.values()),
        pending_accounts=int(pending or 0),
        failed_logins_24h=int(failed_24h or 0),
        recent_failed_logins=[FailedLogin(**r) for r in recent],
        backup=BackupStatus(**BACKUP_INFO),
    )
