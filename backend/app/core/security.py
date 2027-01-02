"""Şifre ve JWT yardımcıları (DC-04).

- Şifreler bcrypt ile hash'lenir; düz metin şifre hiçbir yerde saklanmaz (FR-02).
- Giriş başarılı olunca bir erişim belirteci (JWT) üretilir. Süresi role göre
  hareketsizlik süresidir (FR-05): hasta/bakıcı 30 dk, doktor/yönetici 15 dk.
  Her başarılı istekte yeni belirteç verilir; böylece süre son işlemden itibaren sayılır.
- Şifre sıfırlama belirteci (FR-04) 30 dk geçerlidir ve tek kullanımlıktır: içinde
  mevcut şifre özetinden türetilen bir parmak izi vardır, şifre değişince geçersizleşir.

Bu modül veritabanına dokunmaz; yalnızca saf fonksiyonlar içerir.
MFA ileride eklenirse (FR-03, sonraki aşama) şifre kontrolü ile token üretimi
ayrı fonksiyonlar olduğu için araya bir doğrulama adımı eklenebilir.
"""
from datetime import datetime, timedelta, timezone

import hashlib
import hmac

import bcrypt
import jwt

from app.core.config import settings

JWT_ALGORITHM = "HS256"
BCRYPT_ROUNDS = 12


class TokenError(Exception):
    """Token geçersiz, bozuk veya süresi dolmuş."""

    def __init__(self, message: str, expired: bool = False):
        super().__init__(message)
        self.expired = expired


def hash_password(password: str) -> str:
    """Şifreyi bcrypt ile hash'ler. Sonuç `Users.password_hash` alanına yazılır."""
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Girilen şifre kayıtlı hash ile eşleşiyor mu?"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # Bozuk veya boş hash: eşleşmiyor say.
        return False


def create_access_token(
    user_id: int, role: str, expires_minutes: int | None = None, remember: bool = False
) -> str:
    """Kullanıcı için imzalı bir erişim belirteci üretir.

    remember=True (CR-09 "Beni hatırla") yalnızca hasta ve bakıcıda geçerlidir: belirteç
    REMEMBER_ME_DAYS gün geçerli olur ve içine "rem" işareti konur; kayan oturumda
    yenilenirken aynı süre korunur. Doktor ve yöneticide işaret yok sayılır.
    """
    now = datetime.now(timezone.utc)
    remember = remember and settings.can_remember(role)
    if expires_minutes is not None:
        minutes = expires_minutes
    elif remember:
        minutes = settings.REMEMBER_ME_DAYS * 24 * 60
    else:
        minutes = settings.session_minutes(role)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    if remember:
        payload["rem"] = True
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Belirteci doğrular ve içeriğini döner. Geçersizse TokenError fırlatır."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Oturum süresi doldu.", expired=True) from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Geçersiz oturum bilgisi.") from exc

    if not str(payload.get("sub", "")).isdigit() or payload.get("purpose"):
        raise TokenError("Geçersiz oturum bilgisi.")
    return payload


# ---------------------------------------------------------------- şifre sıfırlama (FR-04)
_RESET_PURPOSE = "password_reset"


def _hash_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:24]


def create_reset_token(user_id: int, password_hash: str) -> str:
    """30 dk geçerli, tek kullanımlık şifre sıfırlama belirteci."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "purpose": _RESET_PURPOSE,
        "fp": _hash_fingerprint(password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=settings.PASSWORD_RESET_MIN),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)


def read_reset_token(token: str) -> tuple[int, str]:
    """(user_id, parmak izi) döner; süresi dolmuşsa veya amacı farklıysa TokenError."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Şifre sıfırlama bağlantısının süresi dolmuş.", expired=True) from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Şifre sıfırlama bağlantısı geçersiz.") from exc
    if payload.get("purpose") != _RESET_PURPOSE or not str(payload.get("sub", "")).isdigit():
        raise TokenError("Şifre sıfırlama bağlantısı geçersiz.")
    return int(payload["sub"]), str(payload.get("fp", ""))


def reset_fingerprint_matches(password_hash: str, fp: str) -> bool:
    return hmac.compare_digest(_hash_fingerprint(password_hash), fp)
