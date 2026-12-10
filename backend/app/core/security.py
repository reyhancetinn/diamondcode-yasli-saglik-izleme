"""Şifre ve JWT yardımcıları (DC-04).

- Şifreler bcrypt ile hash'lenir; düz metin şifre hiçbir yerde saklanmaz (FR-02).
- Giriş başarılı olunca bir erişim belirteci (JWT) üretilir; süresi
  JWT_EXPIRES_MIN dakikadır (FR-05, varsayılan 30 dk).

Bu modül veritabanına dokunmaz; yalnızca saf fonksiyonlar içerir.
MFA ileride eklenirse (FR-03, sonraki aşama) şifre kontrolü ile token üretimi
ayrı fonksiyonlar olduğu için araya bir doğrulama adımı eklenebilir.
"""
from datetime import datetime, timedelta, timezone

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


def create_access_token(user_id: int, role: str, expires_minutes: int | None = None) -> str:
    """Kullanıcı için imzalı bir erişim belirteci üretir."""
    now = datetime.now(timezone.utc)
    minutes = settings.JWT_EXPIRES_MIN if expires_minutes is None else expires_minutes
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Belirteci doğrular ve içeriğini döner. Geçersizse TokenError fırlatır."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Oturum süresi doldu.", expired=True) from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Geçersiz oturum bilgisi.") from exc

    if not str(payload.get("sub", "")).isdigit():
        raise TokenError("Geçersiz oturum bilgisi.")
    return payload
