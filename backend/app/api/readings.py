"""Sağlık ölçümleri (DC-09, FR-13–FR-20).

Uç noktalar:
    POST /api/patients/{patient_id}/readings       -> ölçüm ekle
    GET  /api/patients/{patient_id}/readings?days=7 -> ölçümleri listele
    POST /api/readings/{reading_id}/void            -> gerekçeyle iptal et

Kurallar:
- Altı tür: GLUCOSE, BP, HEART_RATE, SPO2, TEMPERATURE, WEIGHT.
- Kan şekeri mmol/L girilirse mg/dL'ye çevrilir (× 18,016) ve mg/dL saklanır (FR-16).
- Mantıksız değerler reddedilir (ör. SpO2 = 120) -> 422.
- Ekleme: hasta kendine, ölçüm girme izinli bakıcı, atanmış doktor (yetki patient_access'te).
- Ekledikten sonra kural motoru çalışır (evaluate_reading) ve ölçümle birlikte tek
  işlemde commit edilir; üretilen uyarılar yanıtta döner (demoda "uyarı oluştu" anı).
- Listeleme: hasta kendi, atanmış doktor, ölçüm görme izinli bakıcı.
- İptal: yalnızca hasta veya atanmış doktor; gerekçe zorunlu; bakıcı iptal edemez.
- Tüm zamanlar UTC saklanır (BR-05).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.db.session import get_db
from app.services.audit import log_action
from app.services.patient_access import PatientAccess, get_access
from app.services.rule_engine import evaluate_reading

router = APIRouter(tags=["readings"])

MMOL_TO_MGDL = Decimal("18.016")  # FR-16: kan şekeri mmol/L -> mg/dL

# Tür bazlı giriş kuralları. Sınırlar KLİNİK DEĞİL, yalnızca mantık denetimidir:
# fizyolojik olarak imkânsız/yanlış girişleri eler (eşikler doktor kuralından gelir).
#   units       : kabul edilen birimler (glukozda iki birim)
#   store_unit  : veritabanına yazılan birim
#   lo/hi       : birincil değerin kabul aralığı (dönüşümden sonra)
#   needs_bp    : ikincil (diyastolik) değer zorunlu mu
READING_SPEC: dict[str, dict] = {
    "GLUCOSE":     {"units": {"mg/dL", "mmol/L"}, "store_unit": "mg/dL", "lo": 20,  "hi": 800, "needs_bp": False},
    "BP":          {"units": {"mmHg"},            "store_unit": "mmHg",  "lo": 50,  "hi": 300, "needs_bp": True,
                    "dia_lo": 30, "dia_hi": 200},
    "HEART_RATE":  {"units": {"bpm"},             "store_unit": "bpm",   "lo": 20,  "hi": 300, "needs_bp": False},
    "SPO2":        {"units": {"%"},               "store_unit": "%",     "lo": 50,  "hi": 100, "needs_bp": False},
    "TEMPERATURE": {"units": {"°C"},              "store_unit": "°C",    "lo": 30,  "hi": 45,  "needs_bp": False},
    "WEIGHT":      {"units": {"kg"},              "store_unit": "kg",    "lo": 2,   "hi": 400, "needs_bp": False},
}
READING_TYPES = tuple(READING_SPEC.keys())


# ----------------------------------------------------------------- şemalar
class ReadingCreate(BaseModel):
    reading_type: str
    value_primary: float
    value_secondary: float | None = None  # yalnızca BP (diyastolik)
    unit: str
    measured_at: datetime | None = None   # verilmezse "şimdi" (UTC)
    context_tag: str | None = Field(default=None, max_length=30)  # açlık/tokluk (ops.)


class VoidRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


class AlertBrief(BaseModel):
    alert_id: int
    severity: str
    status: str
    message: str


class ReadingCreated(BaseModel):
    reading_id: int
    patient_id: int
    reading_type: str
    value_primary: float
    value_secondary: float | None
    unit: str
    measured_at: datetime
    status: str
    triggered_alerts: list[AlertBrief]


class ReadingOut(BaseModel):
    reading_id: int
    patient_id: int
    reading_type: str
    value_primary: float
    value_secondary: float | None
    unit: str
    measured_at: datetime
    source: str
    context_tag: str | None
    status: str
    void_reason: str | None
    entered_by_user_id: int
    entered_by_name: str


# ----------------------------------------------------------------- yardımcılar
def _invalid(msg: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)


def _to_utc_naive(dt: datetime | None) -> datetime:
    """Girilen zamanı UTC'ye çevirip saat dilimi bilgisi olmadan döner (BR-05)."""
    if dt is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _normalize(body: ReadingCreate) -> tuple[Decimal, Decimal | None, str]:
    """Türü/birimi doğrular, gerekli dönüşümü yapar, (birincil, ikincil, saklanacak birim) döner."""
    rtype = body.reading_type
    spec = READING_SPEC.get(rtype)
    if spec is None:
        raise _invalid(f"Geçersiz ölçüm türü. Beklenen: {', '.join(READING_TYPES)}.")
    if body.unit not in spec["units"]:
        raise _invalid(f"{rtype} için geçersiz birim '{body.unit}'. Beklenen: {', '.join(sorted(spec['units']))}.")

    primary = Decimal(str(body.value_primary))
    # Kan şekeri mmol/L -> mg/dL (FR-16)
    if rtype == "GLUCOSE" and body.unit == "mmol/L":
        primary = (primary * MMOL_TO_MGDL).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    lo, hi = spec["lo"], spec["hi"]
    if not (Decimal(lo) <= primary <= Decimal(hi)):
        raise _invalid(f"{rtype} değeri {spec['store_unit']} biriminde {lo}–{hi} aralığında olmalı (girilen: {primary}).")

    secondary: Decimal | None = None
    if spec["needs_bp"]:
        if body.value_secondary is None:
            raise _invalid("Tansiyon için küçük tansiyon (diyastolik) değeri zorunludur.")
        secondary = Decimal(str(body.value_secondary))
        if not (Decimal(spec["dia_lo"]) <= secondary <= Decimal(spec["dia_hi"])):
            raise _invalid(f"Diyastolik değer {spec['dia_lo']}–{spec['dia_hi']} aralığında olmalı (girilen: {secondary}).")
        if primary <= secondary:
            raise _invalid("Büyük tansiyon (sistolik), küçük tansiyondan (diyastolik) büyük olmalıdır.")
    elif body.value_secondary is not None:
        raise _invalid(f"{rtype} için ikincil değer girilemez (yalnızca tansiyonda kullanılır).")

    return primary, secondary, spec["store_unit"]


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


# ----------------------------------------------------------------- uç noktalar
@router.post("/patients/{patient_id}/readings", response_model=ReadingCreated,
             status_code=status.HTTP_201_CREATED)
def create_reading(
    patient_id: int,
    body: ReadingCreate,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    access = _require(get_access(db, patient_id, user.user_id))
    if not access.can_enter_readings:
        raise _deny(db, request, user, patient_id, "ölçüm ekleme")

    primary, secondary, store_unit = _normalize(body)
    measured_at = _to_utc_naive(body.measured_at)
    # Ölçüm zamanı gelecekte olamaz (laboratuvardaki collected_at kontrolüyle tutarlı).
    # Saat farkları için küçük bir tolerans bırakılır.
    if measured_at > datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=5):
        raise _invalid("Ölçüm zamanı gelecekte olamaz.")

    try:
        result = db.execute(
            text(
                """
                INSERT INTO HealthReadings
                    (patient_id, entered_by_user_id, reading_type, value_primary, value_secondary,
                     unit, measured_at, source, context_tag, status)
                VALUES
                    (:pid, :uid, :rtype, :vp, :vs, :unit, :mat, 'MANUAL', :ctx, 'ACTIVE')
                """
            ),
            {
                "pid": patient_id, "uid": user.user_id, "rtype": body.reading_type,
                "vp": primary, "vs": secondary, "unit": store_unit,
                "mat": measured_at, "ctx": (body.context_tag or None),
            },
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Aynı ölçüm zaten kayıtlı (aynı tür ve ölçüm zamanı).")

    reading_id = int(result.lastrowid)

    # Kural motoru (DC-08): ölçümü değerlendirir, gerekirse uyarı üretir. Commit etmez.
    alert_ids = evaluate_reading(db, reading_id)

    log_action(
        db, "READING_CREATE", "SUCCESS", user_id=user.user_id, patient_id=patient_id,
        entity_type="HealthReadings", entity_id=reading_id,
        ip_address=request.client.host if request.client else None,
        details=f"tür: {body.reading_type}",  # BR-31: ölçüm değeri yazılmaz
    )
    db.commit()  # ölçüm + uyarılar + denetim kaydı tek işlemde kalıcı olur

    alerts: list[AlertBrief] = []
    if alert_ids:
        rows = db.execute(
            text(
                "SELECT alert_id, severity, status, message FROM Alerts "
                "WHERE alert_id IN :ids ORDER BY alert_id"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": alert_ids},
        ).mappings().all()
        alerts = [AlertBrief(**r) for r in rows]

    return ReadingCreated(
        reading_id=reading_id, patient_id=patient_id, reading_type=body.reading_type,
        value_primary=float(primary), value_secondary=(float(secondary) if secondary is not None else None),
        unit=store_unit, measured_at=measured_at, status="ACTIVE", triggered_alerts=alerts,
    )


@router.get("/patients/{patient_id}/readings", response_model=list[ReadingOut])
def list_readings(
    patient_id: int,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    days: int = Query(default=7, ge=1, le=3650),
):
    access = _require(get_access(db, patient_id, user.user_id))
    if not access.can_view_readings:
        raise _deny(db, request, user, patient_id, "ölçüm görüntüleme")

    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    rows = db.execute(
        text(
            """
            SELECT hr.reading_id, hr.patient_id, hr.reading_type, hr.value_primary, hr.value_secondary,
                   hr.unit, hr.measured_at, hr.source, hr.context_tag, hr.status, hr.void_reason,
                   hr.entered_by_user_id, u.full_name AS entered_by_name
            FROM HealthReadings hr
            JOIN Users u ON u.user_id = hr.entered_by_user_id
            WHERE hr.patient_id = :pid AND hr.measured_at >= :since
            ORDER BY hr.measured_at DESC, hr.reading_id DESC
            """
        ),
        {"pid": patient_id, "since": since},
    ).mappings().all()
    return [ReadingOut(**r) for r in rows]


@router.post("/readings/{reading_id}/void", response_model=ReadingOut)
def void_reading(
    reading_id: int,
    body: VoidRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    reading = db.execute(
        text("SELECT reading_id, patient_id, status FROM HealthReadings WHERE reading_id = :id"),
        {"id": reading_id},
    ).mappings().first()
    if reading is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ölçüm bulunamadı.")

    access = _require(get_access(db, reading["patient_id"], user.user_id))
    if not access.can_void:  # yalnızca hasta veya atanmış doktor; bakıcı asla
        raise _deny(db, request, user, reading["patient_id"], "ölçüm iptali")

    if reading["status"] == "VOIDED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu ölçüm zaten iptal edilmiş.")

    db.execute(
        text("UPDATE HealthReadings SET status = 'VOIDED', void_reason = :r WHERE reading_id = :id"),
        {"r": body.reason.strip(), "id": reading_id},
    )
    log_action(
        db, "READING_VOID", "SUCCESS", user_id=user.user_id, patient_id=reading["patient_id"],
        entity_type="HealthReadings", entity_id=reading_id,
        ip_address=request.client.host if request.client else None,
        details="ölçüm iptal edildi",  # BR-31: ölçüm değeri yazılmaz
    )
    db.commit()

    row = db.execute(
        text(
            """
            SELECT hr.reading_id, hr.patient_id, hr.reading_type, hr.value_primary, hr.value_secondary,
                   hr.unit, hr.measured_at, hr.source, hr.context_tag, hr.status, hr.void_reason,
                   hr.entered_by_user_id, u.full_name AS entered_by_name
            FROM HealthReadings hr JOIN Users u ON u.user_id = hr.entered_by_user_id
            WHERE hr.reading_id = :id
            """
        ),
        {"id": reading_id},
    ).mappings().first()
    return ReadingOut(**row)
