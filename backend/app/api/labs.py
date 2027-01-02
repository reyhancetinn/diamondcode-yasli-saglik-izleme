"""Laboratuvar sonuçları (DC-10, FR-38, FR-39).

Uç noktalar:
    GET  /api/labs/tests                  -> desteklenen test listesi (FR-38)
    POST /api/patients/{patient_id}/labs  -> sonuç ekle (hasta kendine veya atanmış doktor)
    GET  /api/patients/{patient_id}/labs  -> sonuçları listele
    PATCH /api/labs/{lab_id}/comment      -> doktor yorumu ekle/güncelle (FR-39)

Kurallar:
- Ekleme (FR-38, BR-26): hasta kendi sonucunu, atanmış doktor hastasının sonucunu girer.
  Bakıcı ve yönetici giremez. Doktor yorumunu yalnızca atanmış doktor yazar.
- Test adı desteklenen listeden olmalıdır; listede olmayan ad uyarıyla reddedilir (FR-38).
- Karşılaştırma (FR-39): ekran, aynı testin son 5 sonucunu tarih sırasıyla ve birimiyle gösterir.
  Sistem sonuçlardan tanı çıkarmaz.
- Görüntüleme: hasta kendi, atanmış doktor, laboratuvar görme izinli bakıcı.
  Atanmamış doktor ve izinsiz bakıcı -> 403.
- Referans aralığı verildiyse alt sınır üst sınırı aşamaz (şema CHECK ile de korunur).
- Tüm zamanlar UTC saklanır (BR-05); collected_at bir tarihtir.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.db.session import get_db
from app.services.audit import log_action
from app.services.patient_access import PatientAccess, get_access

router = APIRouter(tags=["labs"])

# FR-38: desteklenen testler ve olağan birimleri. "Diğer" seçeneği SRS'teki "ve diğerleri"
# içindir; test adı yine bu listeden seçilir, serbest metin kabul edilmez.
SUPPORTED_TESTS: dict[str, str] = {
    "HbA1c": "%",
    "Açlık kan şekeri": "mg/dL",
    "Total kolesterol": "mg/dL",
    "LDL kolesterol": "mg/dL",
    "HDL kolesterol": "mg/dL",
    "Trigliserit": "mg/dL",
    "Kreatinin": "mg/dL",
    "eGFR": "mL/dk/1,73m²",
    "Hemoglobin": "g/dL",
    "TSH": "mIU/L",
    "B12 vitamini": "pg/mL",
    "D vitamini": "ng/mL",
    "Ferritin": "ng/mL",
    "Sodyum": "mmol/L",
    "Potasyum": "mmol/L",
}


# Proje 3 · İ-6: test seçilince önerilen referans aralığı.
# Referans aralıkları laboratuvara, yaşa ve cinsiyete göre değişir; bu yüzden ÖNCE hastanın aynı
# test için bir önceki sonucundaki aralık önerilir (genelde aynı laboratuvar). Önceki sonuç yoksa
# aşağıdaki genel yetişkin örnek aralığı önerilir. Değerler tek bir kaynaktan alınmıştır ve
# yalnızca kaynakta açık değeri olan testler listelenmiştir; diğerlerinde öneri yoktur.
# Kaynak: Merck Manual (Tüketici Sürümü), "Blood Tests" tablosu,
#   https://merckmanuals.com/home/multimedia/table/blood-tests
# (Sodyum ve potasyumda mEq/L = mmol/L; TSH'de m units/L = mIU/L.)
GENERAL_REFERENCE_SOURCE = "kaynak: Merck Manual Tüketici Sürümü, Blood Tests tablosu"
GENERAL_REFERENCE: dict[str, tuple[float, float] | dict[str, tuple[float, float]]] = {
    "Açlık kan şekeri": (70, 110),
    "Trigliserit": (40, 200),
    "HDL kolesterol": (30, 70),
    "Kreatinin": (0.6, 1.2),
    "TSH": (0.5, 5.0),
    "Sodyum": (135, 145),
    "Potasyum": (3.5, 5.0),
    "Hemoglobin": {"K": (12, 16), "E": (13, 18)},
}

# ----------------------------------------------------------------- şemalar
class LabCreate(BaseModel):
    test_name: str = Field(min_length=1, max_length=60)
    result_value: float
    unit: str = Field(min_length=1, max_length=20)
    collected_at: date
    source: str = Field(min_length=1, max_length=120)
    ref_range_low: float | None = None
    ref_range_high: float | None = None
    doctor_comment: str | None = None

    @field_validator("test_name")
    @classmethod
    def _supported(cls, v: str) -> str:
        v = v.strip()
        if v not in SUPPORTED_TESTS:
            raise ValueError("Bu test desteklenen test listesinde yok. Lütfen listeden bir test seçin.")
        return v


class CommentUpdate(BaseModel):
    doctor_comment: str = Field(min_length=1, max_length=2000)

    @field_validator("doctor_comment")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Yorum boş olamaz.")
        return v


class SupportedTest(BaseModel):
    test_name: str
    unit: str


class ReferenceSuggestion(BaseModel):
    ref_range_low: float | None
    ref_range_high: float | None
    basis: str            # "previous" | "general" | "none"
    note: str


class LabOut(BaseModel):
    lab_id: int
    patient_id: int
    test_name: str
    result_value: float
    unit: str
    collected_at: date
    source: str
    ref_range_low: float | None
    ref_range_high: float | None
    doctor_comment: str | None
    entered_by_user_id: int
    entered_by_name: str
    created_at: str


# ----------------------------------------------------------------- yardımcılar
def _require(access: PatientAccess | None) -> PatientAccess:
    if access is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hasta bulunamadı.")
    return access


def _deny(db: Session, request: Request, user: CurrentUser, patient_id: int, what: str) -> HTTPException:
    log_action(
        db, "ACCESS_DENIED", "DENIED", user_id=user.user_id, patient_id=patient_id,
        ip_address=request.client.host if request.client else None,
        details=f"{request.method} {request.url.path} ({what}; rol: {user.role})",
    )
    db.commit()
    return HTTPException(status.HTTP_403_FORBIDDEN, "Bu hasta için yetkiniz yok.")


_SELECT = """
    SELECT l.lab_id, l.patient_id, l.test_name, l.result_value, l.unit, l.collected_at, l.source,
           l.ref_range_low, l.ref_range_high, l.doctor_comment,
           l.entered_by_user_id, u.full_name AS entered_by_name, l.created_at
    FROM LaboratoryResults l
    JOIN Users u ON u.user_id = l.entered_by_user_id
"""


def _row_to_out(r) -> LabOut:
    d = dict(r)
    d["created_at"] = d["created_at"].isoformat(sep=" ")
    return LabOut(**d)


# ----------------------------------------------------------------- uç noktalar
@router.get("/labs/tests", response_model=list[SupportedTest])
def supported_tests(user: CurrentUser = Depends(get_current_user)):
    return [SupportedTest(test_name=k, unit=v) for k, v in SUPPORTED_TESTS.items()]


@router.post("/patients/{patient_id}/labs", response_model=LabOut, status_code=status.HTTP_201_CREATED)
def create_lab(
    patient_id: int,
    body: LabCreate,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    access = _require(get_access(db, patient_id, user.user_id))
    if not (access.is_doctor or access.is_self):  # hasta kendine, atanmış doktor hastasına
        raise _deny(db, request, user, patient_id, "laboratuvar sonucu ekleme")
    if body.doctor_comment and body.doctor_comment.strip() and not access.is_doctor:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Doktor yorumunu yalnızca atanmış doktor yazabilir.")

    if body.collected_at > date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Numune tarihi gelecekte olamaz.")
    if (body.ref_range_low is not None and body.ref_range_high is not None
            and body.ref_range_low > body.ref_range_high):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Referans aralığında alt sınır üst sınırdan büyük olamaz.")

    result = db.execute(
        text(
            """
            INSERT INTO LaboratoryResults
                (patient_id, entered_by_user_id, test_name, result_value, unit, collected_at,
                 source, ref_range_low, ref_range_high, doctor_comment)
            VALUES
                (:pid, :uid, :tname, :val, :unit, :cat, :src, :lo, :hi, :cmt)
            """
        ),
        {
            "pid": patient_id, "uid": user.user_id, "tname": body.test_name.strip(),
            "val": body.result_value, "unit": body.unit.strip(), "cat": body.collected_at,
            "src": body.source.strip(), "lo": body.ref_range_low, "hi": body.ref_range_high,
            "cmt": (body.doctor_comment.strip() if body.doctor_comment and body.doctor_comment.strip() else None),
        },
    )
    lab_id = int(result.lastrowid)
    log_action(
        db, "LAB_CREATE", "SUCCESS", user_id=user.user_id, patient_id=patient_id,
        entity_type="LaboratoryResults", entity_id=lab_id,
        ip_address=request.client.host if request.client else None,
        details=f"test: {body.test_name.strip()[:60]}",  # BR-31: sonuç değeri yazılmaz
    )
    db.commit()

    row = db.execute(text(_SELECT + " WHERE l.lab_id = :id"), {"id": lab_id}).mappings().first()
    return _row_to_out(row)


@router.get("/patients/{patient_id}/labs", response_model=list[LabOut])
def list_labs(
    patient_id: int,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    access = _require(get_access(db, patient_id, user.user_id))
    if not access.can_view_labs:
        raise _deny(db, request, user, patient_id, "laboratuvar görüntüleme")

    rows = db.execute(
        text(_SELECT + " WHERE l.patient_id = :pid ORDER BY l.collected_at DESC, l.lab_id DESC"),
        {"pid": patient_id},
    ).mappings().all()
    return [_row_to_out(r) for r in rows]


@router.patch("/labs/{lab_id}/comment", response_model=LabOut)
def update_comment(
    lab_id: int,
    body: CommentUpdate,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """FR-39: atanmış doktor sonucu geçmişle karşılaştırıp yorum ekler."""
    lab = db.execute(
        text("SELECT lab_id, patient_id FROM LaboratoryResults WHERE lab_id = :id"), {"id": lab_id}
    ).mappings().first()
    if lab is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sonuç bulunamadı.")
    access = _require(get_access(db, lab["patient_id"], user.user_id))
    if not access.is_doctor:
        raise _deny(db, request, user, lab["patient_id"], "laboratuvar yorumu")
    db.execute(
        text(
            "UPDATE LaboratoryResults SET doctor_comment = :c, reviewed_by_user_id = :u WHERE lab_id = :id"
        ),
        {"c": body.doctor_comment, "u": user.user_id, "id": lab_id},
    )
    log_action(
        db, "LAB_COMMENT", "SUCCESS", user_id=user.user_id, patient_id=lab["patient_id"],
        entity_type="LaboratoryResults", entity_id=lab_id,
        ip_address=request.client.host if request.client else None,
        details="doktor yorumu kaydedildi",
    )
    db.commit()
    row = db.execute(text(_SELECT + " WHERE l.lab_id = :id"), {"id": lab_id}).mappings().first()
    return _row_to_out(row)


@router.get("/patients/{patient_id}/labs/reference", response_model=ReferenceSuggestion)
def reference_suggestion(
    patient_id: int,
    request: Request,
    test_name: str = Query(min_length=1, max_length=60),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Proje 3 · İ-6: sonuç girerken önerilen referans aralığı (yalnızca öneri; kullanıcı değiştirir)."""
    access = _require(get_access(db, patient_id, user.user_id))
    if not (access.is_doctor or access.is_self):  # sonuç girebilenler (create_lab ile aynı)
        raise _deny(db, request, user, patient_id, "laboratuvar referans önerisi")
    test_name = test_name.strip()
    if test_name not in SUPPORTED_TESTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Bu test desteklenen test listesinde yok. Lütfen listeden bir test seçin.")

    prev = db.execute(
        text(
            """
            SELECT ref_range_low, ref_range_high, collected_at, source FROM LaboratoryResults
            WHERE patient_id = :pid AND test_name = :t
              AND (ref_range_low IS NOT NULL OR ref_range_high IS NOT NULL)
            ORDER BY collected_at DESC, lab_id DESC LIMIT 1
            """
        ),
        {"pid": patient_id, "t": test_name},
    ).mappings().first()
    if prev:
        return ReferenceSuggestion(
            ref_range_low=_f(prev["ref_range_low"]), ref_range_high=_f(prev["ref_range_high"]), basis="previous",
            note=(f"Önceki sonucunuzdaki aralık ({prev['collected_at'].strftime('%d.%m.%Y')}, {prev['source']}). "
                  "Kâğıdınızdaki aralık farklıysa onu yazın."),
        )

    ref = GENERAL_REFERENCE.get(test_name)
    if isinstance(ref, dict):
        gender = db.execute(text("SELECT gender FROM Patients WHERE patient_id = :pid"), {"pid": patient_id}).scalar()
        ref = ref.get(gender or "")
    if ref:
        return ReferenceSuggestion(
            ref_range_low=ref[0], ref_range_high=ref[1], basis="general",
            note=(f"Genel yetişkin örnek aralığı ({GENERAL_REFERENCE_SOURCE}). Aralıklar laboratuvara göre "
                  "değişir; laboratuvar kâğıdınızdaki aralığı esas alın."),
        )
    return ReferenceSuggestion(
        ref_range_low=None, ref_range_high=None, basis="none",
        note="Bu test için önerilen aralık yok; laboratuvar kâğıdınızdaki aralığı yazın.",
    )


def _f(v) -> float | None:
    return None if v is None else float(v)
