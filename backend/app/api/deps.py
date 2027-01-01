"""Ortak yetki bağımlılıkları (DC-04, RBAC).

Tüm modüller giriş yapmış kullanıcıyı ve rolünü buradan alır:

    from fastapi import Depends
    from app.api.deps import CurrentUser, Role, get_current_user, require_role

    @router.get("/ornek")
    def ornek(user: CurrentUser = Depends(get_current_user)):
        ...                                   # giriş yapmış herkes

    @router.post("/rules")
    def kural_olustur(user: CurrentUser = Depends(require_role(Role.DOKTOR))):
        ...                                   # yalnızca doktor

Davranış:
- Token yok, bozuk veya süresi dolmuş  -> 401
- Hesap bulunamadı veya pasif           -> 401
- Rol uygun değil                       -> 403 (+ AuditLogs'a ACCESS_DENIED)
"""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import TokenError, create_access_token, decode_access_token
from app.db.session import get_db
from app.services.audit import log_action


class Role:
    """Roles tablosundaki rol adları (db/seed.sql ile birebir aynı)."""

    HASTA = "HASTA"
    DOKTOR = "DOKTOR"
    BAKICI = "BAKICI"
    YONETICI = "YONETICI"


@dataclass(frozen=True)
class CurrentUser:
    user_id: int
    email: str
    full_name: str
    role: str


_bearer = HTTPBearer(auto_error=False)

_USER_QUERY = text(
    """
    SELECT u.user_id, u.email, u.full_name, u.is_active, r.role_name
    FROM Users u
    JOIN Roles r ON r.role_id = u.role_id
    WHERE u.user_id = :user_id
    """
)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


SESSION_HEADER = "X-Session-Token"
# Ekranın kendi kendine yaptığı yenilemeler (uyarı rozeti, 30 sn'lik liste) bu başlığı gönderir.
# Bu istekler oturumu uzatmaz; aksi hâlde açık bırakılan sekme hiç zaman aşımına uğramazdı (FR-05).
BACKGROUND_HEADER = "X-Background-Refresh"


def get_current_user(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    """İstekteki Bearer token'ı doğrular ve aktif kullanıcıyı döner."""
    if credentials is None:
        raise _unauthorized("Bu işlem için giriş yapmanız gerekiyor.")

    try:
        payload = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise _unauthorized(str(exc)) from exc

    row = db.execute(_USER_QUERY, {"user_id": int(payload["sub"])}).mappings().first()
    if row is None or not row["is_active"]:
        raise _unauthorized("Hesap bulunamadı veya aktif değil.")

    # FR-05 kayan oturum: her başarılı istekte süre yeniden başlar. Yeni belirteç
    # yanıt başlığında döner; frontend saklar. Hareketsiz kalan kullanıcının belirteci
    # role göre 15/30 dk sonra geçersiz olur ve ilk istek "Oturum süresi doldu" ile reddedilir.
    # CR-09: "Beni hatırla" ile açılan oturum (rem) aynı uzun süreyle yenilenir; rol
    # doktor/yöneticiye çevrilmişse create_access_token işareti yok sayar ve kısa oturuma döner.
    if request.headers.get(BACKGROUND_HEADER) != "1":
        response.headers[SESSION_HEADER] = create_access_token(
            row["user_id"], row["role_name"], remember=bool(payload.get("rem"))
        )

    # Rol token'dan değil veritabanından alınır: yönetici rolü değiştirirse
    # eski token yeni rolle çalışmaz.
    return CurrentUser(
        user_id=row["user_id"],
        email=row["email"],
        full_name=row["full_name"],
        role=row["role_name"],
    )


def require_role(*allowed_roles: str):
    """Yalnızca verilen rollerin geçebildiği bir bağımlılık üretir."""
    if not allowed_roles:
        raise ValueError("require_role en az bir rol almalıdır.")

    def dependency(
        request: Request,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CurrentUser:
        if user.role not in allowed_roles:
            log_action(
                db,
                "ACCESS_DENIED",
                "DENIED",
                user_id=user.user_id,
                ip_address=request.client.host if request.client else None,
                details=f"{request.method} {request.url.path} (rol: {user.role})",
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bu işlem için yetkiniz yok.",
            )
        return user

    return dependency

# ---------------------------------------------------------------- bakıcı izinleri (DC-E2)
# PatientAssignments tablosundaki bakıcı izin sütunları. Sütun adı SQL'e yazıldığı için
# yalnızca bu listedeki adlar kabul edilir.
CAREGIVER_PERMISSIONS = (
    "can_view_readings",
    "can_view_ecg",
    "can_view_labs",
    "can_receive_alerts",
    "can_enter_readings",
)


def check_caregiver_permission(db: Session, caregiver_user_id: int, patient_id: int, permission: str) -> bool:
    """Bakıcının bu hastada verilen izne (ACTIVE atama) sahip olup olmadığını döner.

    Kullanım (örnek: uyarı alma izni):
        if not check_caregiver_permission(db, user.user_id, patient_id, "can_receive_alerts"):
            raise HTTPException(403, "Bu hasta için yetkiniz yok.")
    İzin adı CAREGIVER_PERMISSIONS dışındaysa ValueError fırlatır (programlama hatası).
    """
    if permission not in CAREGIVER_PERMISSIONS:
        raise ValueError(f"Bilinmeyen bakıcı izni: {permission}")
    row = db.execute(
        text(
            f"""
            SELECT 1 FROM PatientAssignments
            WHERE patient_id = :pid AND assignee_user_id = :uid
              AND assignment_type = 'CAREGIVER' AND status = 'ACTIVE'
              AND {permission} = 1
            LIMIT 1
            """
        ),
        {"pid": patient_id, "uid": caregiver_user_id},
    ).first()
    return row is not None
