"""DC-04: şifre ve JWT yardımcılarının testleri (veritabanı gerekmez)."""
import jwt
import pytest

from app.core.config import settings
from app.core.security import (
    JWT_ALGORITHM,
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

# db/seed.sql'deki demo hesapların "Demo1234!Demo" hash'i
SEED_HASH = "$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa"


def test_hash_is_not_plain_text_and_verifies():
    hashed = hash_password("Gizli1234")
    assert hashed != "Gizli1234"
    assert hashed.startswith("$2b$")
    assert verify_password("Gizli1234", hashed)


def test_wrong_password_is_rejected():
    hashed = hash_password("Gizli1234")
    assert not verify_password("yanlis", hashed)


def test_seed_demo_password_matches_seed_hash():
    assert verify_password("Demo1234!Demo", SEED_HASH)


def test_broken_hash_does_not_crash():
    assert not verify_password("Demo1234!Demo", "bozuk-hash")


def test_token_roundtrip_contains_user_and_role():
    token = create_access_token(7, "DOKTOR")
    payload = decode_access_token(token)
    assert payload["sub"] == "7"
    assert payload["role"] == "DOKTOR"


def test_expired_token_is_rejected():
    token = create_access_token(7, "DOKTOR", expires_minutes=-1)
    with pytest.raises(TokenError) as info:
        decode_access_token(token)
    assert info.value.expired


def test_token_signed_with_other_secret_is_rejected():
    forged = jwt.encode({"sub": "1", "role": "YONETICI"}, "baska-anahtar", algorithm=JWT_ALGORITHM)
    with pytest.raises(TokenError):
        decode_access_token(forged)


def test_token_without_numeric_subject_is_rejected():
    token = jwt.encode({"sub": "abc", "role": "HASTA"}, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)
    with pytest.raises(TokenError):
        decode_access_token(token)
