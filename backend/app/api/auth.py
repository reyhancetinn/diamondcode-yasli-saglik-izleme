"""Kayıt ve giriş uç noktaları (DC-03).

POST /api/auth/register  -> rol talebiyle kayıt; hesap PASİF açılır (FR-01)
POST /api/auth/login     -> e-posta + şifre ile giriş, JWT döner (FR-04, FR-05)
GET  /api/auth/me        -> giriş yapmış kullanıcının bilgisi
POST /api/auth/password-reset/request -> sıfırlama bağlantısı iste (FR-04)
POST /api/auth/password-reset/confirm -> bağlantıdaki belirteçle yeni şifre belirle
POST /api/auth/change-password        -> giriş yapmış kullanıcı kendi şifresini değiştirir (İ-7)

Müşteri (Diamond Code) kararları:
- Rol bir "talep"tir; yönetici onayında doğrulanır. YONETICI kayıtta seçilemez.
- Doktordan ruhsat numarası alınır (FR-09).
- KVKK aydınlatma onayı tüm kullanıcılar için zorunludur.
- Şifre en az 12 karakter, en az bir harf ve bir rakam (FR-04).
- Sıfırlama bağlantısı 30 dk geçerli ve tek kullanımlıktır. E-posta servisi sonraki
  aşamada olduğu için geliştirme ortamında (APP_ENV=development) bağlantı sunucu
  konsoluna yazılır ve yanıtta `dev_reset_link` olarak döner; üretimde dönmez.
- MFA sonraki aşamada: şifre doğrulama (`authenticate`) ile token üretimi
  (`create_access_token`) ayrı adımlar olduğu için araya MFA eklenebilir.
"""
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.core.config import settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_reset_token,
    hash_password,
    read_reset_token,
    reset_fingerprint_matches,
    verify_password,
)
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("uvicorn.error")

PASSWORD_MIN = 12  # FR-04
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def check_password_rules(v: str) -> str:
    if len(v) < PASSWORD_MIN:
        raise ValueError(f"Şifre en az {PASSWORD_MIN} karakter olmalıdır.")
    if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
        raise ValueError("Şifre en az bir harf ve bir rakam içermelidir.")
    return v


# ---------------------------------------------------------------- şemalar
class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=150, pattern=_EMAIL_PATTERN)
    password: str = Field(max_length=72)
    phone: str | None = Field(default=None, max_length=20)
    role: Literal["HASTA", "DOKTOR", "BAKICI"]
    kvkk_consent: bool

    # Hasta için zorunlu
    birth_date: date | None = None
    height_cm: float | None = Field(default=None, ge=100, le=230)
    gender: Literal["K", "E"] | None = None   # K: kadın, E: erkek (seed ile aynı biçim)

    # Doktor için zorunlu
    license_no: str | None = Field(default=None, min_length=3, max_length=30)
    specialty: str | None = Field(default=None, min_length=2, max_length=80)
    institution: str | None = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_rules(cls, v: str) -> str:
        return check_password_rules(v)

    @model_validator(mode="after")
    def role_specific_fields(self):
        if not self.kvkk_consent:
            raise ValueError("KVKK aydınlatma metni onaylanmadan kayıt yapılamaz.")
        if self.role == "HASTA":
            if self.birth_date is None or self.height_cm is None:
                raise ValueError("Hasta kaydı için doğum tarihi ve boy zorunludur.")
            if self.birth_date >= date.today():
                raise ValueError("Doğum tarihi bugünden önce olmalıdır.")
        if self.role == "DOKTOR" and (not self.license_no or not self.specialty):
            raise ValueError("Doktor kaydı için ruhsat numarası ve uzmanlık alanı zorunludur.")
        return self


class RegisterResponse(BaseModel):
    user_id: int
    message: str


class LoginRequest(BaseModel):
    email: str = Field(max_length=150)
    password: str = Field(max_length=72)
    remember_me: bool = False   # CR-09: yalnızca hasta ve bakıcıda etkili


class UserInfo(BaseModel):
    user_id: int
    email: str
    full_name: str
    role: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserInfo


# ---------------------------------------------------------------- yardımcılar
def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def authenticate(db: Session, email: str, password: str, ip: str | None) -> dict:
    """Şifreyi doğrular, kilit ve sayaç kurallarını uygular; kullanıcı satırını döner.

    Hata durumunda HTTPException fırlatır. Başarılıysa token ÜRETMEZ
    (MFA ileride bu adımdan sonra eklenebilir).
    """
    user = db.execute(
        text(
            """
            SELECT u.user_id, u.email, u.full_name, u.password_hash, u.is_active,
                   u.failed_login_count, r.role_name,
                   (u.locked_until IS NOT NULL AND u.locked_until > UTC_TIMESTAMP()) AS is_locked
            FROM Users u JOIN Roles r ON r.role_id = u.role_id
            WHERE u.email = :email
            """
        ),
        {"email": email.strip().lower()},
    ).mappings().first()

    generic_error = HTTPException(status.HTTP_401_UNAUTHORIZED, "E-posta veya şifre hatalı.")

    if user is None:
        log_action(db, "LOGIN", "FAILURE", ip_address=ip, details="bilinmeyen e-posta")
        db.commit()
        raise generic_error

    if user["is_locked"]:
        log_action(db, "LOGIN", "DENIED", user_id=user["user_id"], ip_address=ip, details="hesap kilitli")
        db.commit()
        raise HTTPException(
            status.HTTP_423_LOCKED,
            f"Çok sayıda hatalı deneme nedeniyle hesabınız {LOCK_MINUTES} dakika kilitlendi.",
        )

    if not verify_password(password, user["password_hash"]):
        failed = user["failed_login_count"] + 1
        if failed >= MAX_FAILED_LOGINS:
            db.execute(
                text(
                    "UPDATE Users SET failed_login_count = 0, "
                    "locked_until = UTC_TIMESTAMP() + INTERVAL :m MINUTE WHERE user_id = :id"
                ),
                {"m": LOCK_MINUTES, "id": user["user_id"]},
            )
            detail = "hatalı şifre, hesap kilitlendi"
        else:
            db.execute(
                text("UPDATE Users SET failed_login_count = :f WHERE user_id = :id"),
                {"f": failed, "id": user["user_id"]},
            )
            detail = f"hatalı şifre ({failed}/{MAX_FAILED_LOGINS})"
        log_action(db, "LOGIN", "FAILURE", user_id=user["user_id"], ip_address=ip, details=detail)
        db.commit()
        raise generic_error

    # Şifre doğru. Pasif hesap bilgisi yalnızca doğru şifreden sonra söylenir.
    if not user["is_active"]:
        marks = set(
            db.execute(
                text(
                    "SELECT DISTINCT action_type FROM AuditLogs WHERE entity_type = 'Users' AND entity_id = :id "
                    "AND action_type IN ('ACCOUNT_REJECTED', 'ACCOUNT_SUSPENDED')"
                ),
                {"id": user["user_id"]},
            ).scalars()
        )
        suspended = "ACCOUNT_SUSPENDED" in marks
        rejected = "ACCOUNT_REJECTED" in marks
        reason = "hesap askıda" if suspended else "kayıt talebi reddedilmiş" if rejected else "hesap onay bekliyor"
        log_action(db, "LOGIN", "DENIED", user_id=user["user_id"], ip_address=ip, details=reason)
        db.commit()
        if suspended:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Hesabınız yönetici tarafından askıya alındı.")
        if rejected:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Kayıt talebiniz yönetici tarafından reddedildi.")
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Hesabınız yönetici onayı bekliyor.")

    return dict(user)


# ---------------------------------------------------------------- uç noktalar
@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Yeni hesap açar.

    CR-08: Yalnızca doktor hesabı yönetici onayına tabidir (ruhsat kontrolü); pasif açılır.
    Hasta ve bakıcı (yakın) hesabı kayıttan hemen sonra kullanılabilir.
    """
    needs_approval = body.role == "DOKTOR"
    if db.execute(text("SELECT 1 FROM Users WHERE email = :e"), {"e": body.email}).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu e-posta adresiyle kayıtlı bir hesap var.")

    if body.role == "DOKTOR" and db.execute(
        text("SELECT 1 FROM Doctors WHERE license_no = :l"), {"l": body.license_no}
    ).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ruhsat numarasıyla kayıtlı bir doktor var.")

    role_id = db.execute(text("SELECT role_id FROM Roles WHERE role_name = :r"), {"r": body.role}).scalar()

    result = db.execute(
        text(
            """
            INSERT INTO Users (role_id, email, password_hash, full_name, phone, is_active)
            VALUES (:role_id, :email, :hash, :name, :phone, :active)
            """
        ),
        {
            "role_id": role_id,
            "email": body.email,
            "hash": hash_password(body.password),
            "name": body.full_name.strip(),
            "phone": body.phone,
            "active": 0 if needs_approval else 1,
        },
    )
    user_id = result.lastrowid

    if body.role == "HASTA":
        db.execute(
            text(
                """
                INSERT INTO Patients (user_id, birth_date, gender, height_cm, kvkk_consent_at)
                VALUES (:uid, :bd, :g, :h, UTC_TIMESTAMP())
                """
            ),
            {"uid": user_id, "bd": body.birth_date, "g": body.gender, "h": body.height_cm},
        )
    elif body.role == "DOKTOR":
        db.execute(
            text(
                """
                INSERT INTO Doctors (user_id, license_no, specialty, institution)
                VALUES (:uid, :lic, :spec, :inst)
                """
            ),
            {"uid": user_id, "lic": body.license_no, "spec": body.specialty, "inst": body.institution},
        )

    ip = _client_ip(request)
    # KVKK onayı herkes için kayıt altına alınır (hastada ayrıca Patients.kvkk_consent_at).
    log_action(db, "KVKK_CONSENT", "SUCCESS", user_id=user_id, entity_type="Users", entity_id=user_id, ip_address=ip)
    log_action(
        db, "REGISTER", "SUCCESS", user_id=user_id, entity_type="Users", entity_id=user_id,
        ip_address=ip, details=f"talep edilen rol: {body.role}",
    )
    db.commit()

    message = (
        "Kaydınız alındı. Ruhsat bilgileriniz kontrol edildikten sonra yönetici hesabınızı açacak."
        if needs_approval
        else "Kaydınız tamamlandı. Şimdi giriş yapabilirsiniz."
    )
    return RegisterResponse(user_id=user_id, message=message)


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """E-posta ve şifre ile giriş. Başarılıysa role göre 15/30 dk geçerli JWT döner (FR-05).

    CR-09: hasta veya bakıcı "Beni hatırla"yı seçerse oturum 30 gün sürer (kullanıldıkça uzar).
    """
    ip = _client_ip(request)
    user = authenticate(db, body.email, body.password, ip)

    db.execute(
        text(
            "UPDATE Users SET failed_login_count = 0, locked_until = NULL, "
            "last_login_at = UTC_TIMESTAMP() WHERE user_id = :id"
        ),
        {"id": user["user_id"]},
    )
    log_action(db, "LOGIN", "SUCCESS", user_id=user["user_id"], ip_address=ip)
    db.commit()

    remember = body.remember_me and settings.can_remember(user["role_name"])
    return LoginResponse(
        access_token=create_access_token(user["user_id"], user["role_name"], remember=remember),
        expires_in_minutes=(
            settings.REMEMBER_ME_DAYS * 24 * 60 if remember else settings.session_minutes(user["role_name"])
        ),
        user=UserInfo(
            user_id=user["user_id"], email=user["email"], full_name=user["full_name"], role=user["role_name"]
        ),
    )


@router.get("/me", response_model=UserInfo)
def me(user: CurrentUser = Depends(get_current_user)):
    """Giriş yapmış kullanıcının bilgisi (frontend menüyü buna göre gösterir)."""
    return UserInfo(user_id=user.user_id, email=user.email, full_name=user.full_name, role=user.role)


# ---------------------------------------------------------------- şifre sıfırlama (FR-04)
class ResetRequest(BaseModel):
    email: str = Field(max_length=150)


class ResetRequestResponse(BaseModel):
    message: str
    dev_reset_link: str | None = None


class ResetConfirm(BaseModel):
    token: str = Field(min_length=10, max_length=1000)
    new_password: str = Field(max_length=72)

    @field_validator("new_password")
    @classmethod
    def _rules(cls, v: str) -> str:
        return check_password_rules(v)


_RESET_MESSAGE = (
    "Bu e-posta adresi kayıtlıysa şifre sıfırlama bağlantısı gönderildi. "
    "Bağlantı 30 dakika geçerlidir."
)


@router.post("/password-reset/request", response_model=ResetRequestResponse)
def password_reset_request(body: ResetRequest, request: Request, db: Session = Depends(get_db)):
    """Kayıtlı e-postaya 30 dk geçerli bağlantı. Hesabın var olup olmadığı söylenmez."""
    email = body.email.strip().lower()
    row = db.execute(
        text("SELECT user_id, password_hash, is_active FROM Users WHERE email = :e"), {"e": email}
    ).mappings().first()
    ip = _client_ip(request)
    if row is None or not row["is_active"]:
        log_action(db, "PASSWORD_RESET_REQUEST", "FAILURE", ip_address=ip,
                   user_id=row["user_id"] if row else None,
                   details="bilinmeyen e-posta" if row is None else "hesap aktif değil")
        db.commit()
        return ResetRequestResponse(message=_RESET_MESSAGE)

    token = create_reset_token(row["user_id"], row["password_hash"])
    link = f"{settings.FRONTEND_ORIGIN}/sifre-sifirla?token={token}"
    log_action(db, "PASSWORD_RESET_REQUEST", "SUCCESS", user_id=row["user_id"], ip_address=ip,
               entity_type="Users", entity_id=row["user_id"])
    db.commit()

    # E-posta servisi sonraki aşamada. Geliştirmede bağlantı konsola yazılır ve ekranda gösterilir.
    dev = settings.APP_ENV == "development"
    if dev:
        logger.info("Şifre sıfırlama bağlantısı (%s): %s", email, link)
    return ResetRequestResponse(message=_RESET_MESSAGE, dev_reset_link=link if dev else None)


@router.post("/password-reset/confirm", response_model=RegisterResponse)
def password_reset_confirm(body: ResetConfirm, request: Request, db: Session = Depends(get_db)):
    """Belirteç geçerliyse yeni şifreyi kaydeder. Şifre değişince aynı bağlantı tekrar çalışmaz."""
    try:
        user_id, fp = read_reset_token(body.token)
    except TokenError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    row = db.execute(
        text("SELECT user_id, password_hash FROM Users WHERE user_id = :id"), {"id": user_id}
    ).mappings().first()
    if row is None or not reset_fingerprint_matches(row["password_hash"], fp):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bu şifre sıfırlama bağlantısı daha önce kullanılmış.")

    db.execute(
        text(
            "UPDATE Users SET password_hash = :h, failed_login_count = 0, locked_until = NULL "
            "WHERE user_id = :id"
        ),
        {"h": hash_password(body.new_password), "id": user_id},
    )
    log_action(db, "PASSWORD_RESET", "SUCCESS", user_id=user_id, entity_type="Users", entity_id=user_id,
               ip_address=_client_ip(request))
    db.commit()
    return RegisterResponse(user_id=user_id, message="Şifreniz güncellendi. Yeni şifrenizle giriş yapabilirsiniz.")


# ---------------------------------------------------------------- şifre değiştirme (İ-7)
class PasswordChange(BaseModel):
    current_password: str = Field(max_length=72)
    new_password: str = Field(max_length=72)

    @field_validator("new_password")
    @classmethod
    def _rules(cls, v: str) -> str:
        return check_password_rules(v)


@router.post("/change-password", response_model=RegisterResponse)
def change_password(
    body: PasswordChange,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Giriş yapmış kullanıcı kendi şifresini değiştirir (İ-7). Mevcut şifre doğru olmalıdır."""
    ip = _client_ip(request)
    current_hash = db.execute(
        text("SELECT password_hash FROM Users WHERE user_id = :id"), {"id": user.user_id}
    ).scalar()
    if not verify_password(body.current_password, current_hash or ""):
        log_action(db, "PASSWORD_CHANGE", "DENIED", user_id=user.user_id, entity_type="Users",
                   entity_id=user.user_id, ip_address=ip, details="mevcut şifre yanlış")
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mevcut şifreniz yanlış.")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Yeni şifre mevcut şifrenizle aynı olamaz.")

    db.execute(
        text("UPDATE Users SET password_hash = :h WHERE user_id = :id"),
        {"h": hash_password(body.new_password), "id": user.user_id},
    )
    log_action(db, "PASSWORD_CHANGE", "SUCCESS", user_id=user.user_id, entity_type="Users",
               entity_id=user.user_id, ip_address=ip)
    db.commit()
    return RegisterResponse(user_id=user.user_id, message="Şifreniz değiştirildi.")
