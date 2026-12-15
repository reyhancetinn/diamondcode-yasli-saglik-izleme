"""Profil yönetimi (FR-08, FR-09, BR-26 "kendi hesap/profil: O, G").

GET /api/profile  -> giriş yapmış kullanıcının profili
PUT /api/profile  -> profili güncelle

- Herkes: ad soyad ve telefon.
- Hasta (FR-08): doğum tarihi, cinsiyet, boy (100–230 cm), acil durum kişisi, T.C. kimlik no
  (isteğe bağlı) ve KVKK onay bilgisi (salt okunur). Boy değişince BMI geçmiş kilo
  ölçümleri için yeni boyla yeniden hesaplanır (FR-21; BMI saklanmaz, türetilir).
- Doktor (FR-09): uzmanlık ve kurum. Ruhsat numarası kayıtta doğrulandığı için değiştirilemez.
- T.C. kimlik no uygulama düzeyinde AES-256-GCM ile şifrelenir (NFR-03); yanıtta yalnızca
  maskelenmiş hali (ör. *********12) döner, açık hali hiçbir yanıtta yer almaz.
- E-posta ve rol buradan değiştirilemez (rol yönetimi yöneticidedir).
- Her güncelleme AuditLogs'a PROFILE_UPDATE olarak yazılır (değerler yazılmaz).
"""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, get_current_user
from app.core.crypto import DecryptionError, decrypt_text, encrypt_text
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/profile", tags=["profile"])


class ProfileOut(BaseModel):
    user_id: int
    email: str
    role: str
    full_name: str
    phone: str | None
    # hasta
    birth_date: date | None = None
    gender: str | None = None
    height_cm: float | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    identity_no_masked: str | None = None
    kvkk_consent_at: datetime | None = None
    # doktor
    license_no: str | None = None
    specialty: str | None = None
    institution: str | None = None


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    # hasta
    birth_date: date | None = None
    gender: Literal["K", "E"] | None = None
    height_cm: float | None = Field(default=None, ge=100, le=230)
    emergency_contact_name: str | None = Field(default=None, max_length=120)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    identity_no: str | None = Field(default=None, max_length=11)  # boş bırakılırsa değişmez
    clear_identity_no: bool = False
    # doktor
    specialty: str | None = Field(default=None, max_length=80)
    institution: str | None = Field(default=None, max_length=120)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Ad soyad en az 2 karakter olmalıdır.")
        return v

    @field_validator("phone", "emergency_contact_name", "emergency_contact_phone", "specialty", "institution")
    @classmethod
    def _blank_to_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None

    @field_validator("identity_no")
    @classmethod
    def _tckn(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if not is_valid_tckn(v):
            raise ValueError("T.C. kimlik numarası geçersiz.")
        return v


def is_valid_tckn(v: str) -> bool:
    """T.C. kimlik no biçim ve sağlama kontrolü (11 hane, ilk hane 0 değil, iki kontrol hanesi)."""
    if len(v) != 11 or not v.isdigit() or v[0] == "0":
        return False
    d = [int(c) for c in v]
    if ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10 != d[9]:
        return False
    return sum(d[:10]) % 10 == d[10]


def _mask(blob: bytes | None) -> str | None:
    if not blob:
        return None
    try:
        plain = decrypt_text(bytes(blob))
    except DecryptionError:
        return "(çözülemedi)"
    return "*" * 9 + plain[-2:]


def _load(db: Session, user: CurrentUser) -> ProfileOut:
    base = db.execute(
        text("SELECT user_id, email, full_name, phone FROM Users WHERE user_id = :id"), {"id": user.user_id}
    ).mappings().first()
    data: dict = {**dict(base), "role": user.role}
    if user.role == Role.HASTA:
        p = db.execute(
            text(
                """
                SELECT birth_date, gender, height_cm, emergency_contact_name, emergency_contact_phone,
                       identity_no_enc, kvkk_consent_at
                FROM Patients WHERE user_id = :id
                """
            ),
            {"id": user.user_id},
        ).mappings().first()
        if p:
            d = dict(p)
            d["identity_no_masked"] = _mask(d.pop("identity_no_enc"))
            d["height_cm"] = float(d["height_cm"]) if d["height_cm"] is not None else None
            data.update(d)
    elif user.role == Role.DOKTOR:
        d = db.execute(
            text("SELECT license_no, specialty, institution FROM Doctors WHERE user_id = :id"), {"id": user.user_id}
        ).mappings().first()
        if d:
            data.update(dict(d))
    return ProfileOut(**data)


@router.get("", response_model=ProfileOut)
def get_profile(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return _load(db, user)


@router.put("", response_model=ProfileOut)
def update_profile(
    body: ProfileUpdate,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(
        text("UPDATE Users SET full_name = :n, phone = :p WHERE user_id = :id"),
        {"n": body.full_name, "p": body.phone, "id": user.user_id},
    )
    patient_id = None
    if user.role == Role.HASTA:
        if body.birth_date is None or body.height_cm is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Doğum tarihi ve boy zorunludur.")
        if body.birth_date >= date.today():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Doğum tarihi bugünden önce olmalıdır.")
        if bool(body.emergency_contact_name) != bool(body.emergency_contact_phone):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "Acil durum kişisi için ad ve telefonun ikisi de girilmelidir."
            )
        patient_id = db.execute(
            text("SELECT patient_id FROM Patients WHERE user_id = :id"), {"id": user.user_id}
        ).scalar()
        sets = (
            "birth_date = :bd, gender = :g, height_cm = :h, "
            "emergency_contact_name = :ecn, emergency_contact_phone = :ecp"
        )
        params = {
            "bd": body.birth_date, "g": body.gender, "h": body.height_cm,
            "ecn": body.emergency_contact_name, "ecp": body.emergency_contact_phone, "id": user.user_id,
        }
        if body.clear_identity_no:
            sets += ", identity_no_enc = NULL"
        elif body.identity_no:
            sets += ", identity_no_enc = :idn"
            params["idn"] = encrypt_text(body.identity_no)
        db.execute(text(f"UPDATE Patients SET {sets} WHERE user_id = :id"), params)
    elif user.role == Role.DOKTOR:
        if not body.specialty:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Uzmanlık alanı zorunludur.")
        db.execute(
            text("UPDATE Doctors SET specialty = :s, institution = :i WHERE user_id = :id"),
            {"s": body.specialty, "i": body.institution, "id": user.user_id},
        )

    log_action(
        db, "PROFILE_UPDATE", "SUCCESS", user_id=user.user_id, patient_id=patient_id,
        entity_type="Users", entity_id=user.user_id,
        ip_address=request.client.host if request.client else None,
        details="profil güncellendi",
    )
    db.commit()
    return _load(db, user.__class__(user.user_id, user.email, body.full_name, user.role))
