"""Hassas alanların uygulama düzeyinde şifrelenmesi (NFR-03).

SRS: "hassas alanlar (ör. kimlik no) uygulama düzeyinde de şifrelenir; AES-256 veya eşdeğeri".
Bu projede T.C. kimlik numarası (Patients.identity_no_enc) AES-256-GCM ile şifrelenir.

- Anahtar: .env'deki DATA_ENCRYPTION_KEY (32 baytın base64 hali). Üretmek için:
      python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
- Anahtar boşsa geliştirme kolaylığı için JWT_SECRET'tan SHA-256 ile türetilir.
  Üretimde mutlaka ayrı bir anahtar verilmelidir; anahtar repoya eklenmez.
- Saklanan biçim: 1 bayt sürüm + 12 bayt nonce + şifreli metin ve doğrulama etiketi.
  Her şifrelemede rastgele nonce kullanıldığı için aynı değer her seferinde farklı görünür.
"""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

_VERSION = b"\x01"


class DecryptionError(Exception):
    """Şifreli değer çözülemedi (yanlış anahtar veya bozuk veri)."""


def _key() -> bytes:
    if settings.DATA_ENCRYPTION_KEY:
        key = base64.b64decode(settings.DATA_ENCRYPTION_KEY)
        if len(key) != 32:
            raise ValueError("DATA_ENCRYPTION_KEY 32 baytlık (AES-256) bir anahtarın base64 hali olmalıdır.")
        return key
    return hashlib.sha256(("dc-data-key:" + settings.JWT_SECRET).encode("utf-8")).digest()


def encrypt_text(value: str) -> bytes:
    nonce = os.urandom(12)
    return _VERSION + nonce + AESGCM(_key()).encrypt(nonce, value.encode("utf-8"), None)


def decrypt_text(blob: bytes) -> str:
    if not blob or blob[:1] != _VERSION or len(blob) < 1 + 12 + 16:
        raise DecryptionError("Şifreli veri biçimi tanınmadı.")
    try:
        return AESGCM(_key()).decrypt(blob[1:13], blob[13:], None).decode("utf-8")
    except Exception as exc:  # InvalidTag vb.
        raise DecryptionError("Şifreli veri çözülemedi.") from exc
