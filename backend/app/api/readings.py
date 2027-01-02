"""Sağlık ölçümleri (DC-09, FR-13–FR-20).

Uç noktalar:
    POST /api/patients/{patient_id}/readings       -> ölçüm ekle
    GET  /api/patients/{patient_id}/readings?days=7 -> ölçümleri listele
    POST /api/readings/{reading_id}/void            -> gerekçeyle iptal et

Kurallar:
- Altı tür: GLUCOSE, BP, HEART_RATE, SPO2, TEMPERATURE, WEIGHT.
- Kan şekeri mmol/L girilirse mg/dL'ye çevrilir (× 18,016) ve mg/dL saklanır (FR-16).
- Mantıksız değerler reddedilir (ör. SpO2 = 120) -> 422.
- Ekleme: hasta kendine ve ölçüm girme izinli bakıcı (FR-13, BR-26). Doktor ölçüm girmez.
- Ekledikten sonra kural motoru çalışır (evaluate_reading) ve ölçümle birlikte tek
  işlemde commit edilir; üretilen uyarılar yanıtta döner (demoda "uyarı oluştu" anı).
- Listeleme: hasta kendi, atanmış doktor, ölçüm görme izinli bakıcı.
- İptal: yalnızca hasta veya atanmış doktor; gerekçe zorunlu; bakıcı iptal edemez.
- Tüm zamanlar UTC saklanır (BR-05).
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.db.session import get_db
from app.services.audit import log_action
from app.services.patient_access import PatientAccess, get_access
from app.services.rule_engine import evaluate_reading

router = APIRouter(tags=["readings"])

MMOL_TO_MGDL = Decimal("18.016")  # FR-15: kan şekeri mmol/L -> mg/dL
CONFIRM_AGE_DAYS = 7       # BR-06: bundan eski manuel ölçüm açık onay ister
MAX_MANUAL_AGE_DAYS = 30   # BR-06: bundan eski ölçüm elle girilemez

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
# Hata mesajlarında kullanıcıya gösterilen Türkçe adlar (Proje 3: ekranda İngilizce kod görünmez).
READING_LABEL = {
    "GLUCOSE": "Kan şekeri", "BP": "Büyük tansiyon", "HEART_RATE": "Nabız",
    "SPO2": "Oksijen (SpO₂)", "TEMPERATURE": "Vücut ısısı", "WEIGHT": "Kilo",
}


def _num(d: Decimal) -> str:
    """55.00 -> "55", 36.50 -> "36,5" (Türkçe ondalık virgül)."""
    return format(d.normalize(), "f").replace(".", ",")


# ----------------------------------------------------------------- şemalar
class ReadingCreate(BaseModel):
    reading_type: str
    value_primary: float
    value_secondary: float | None = None  # yalnızca BP (diyastolik)
    unit: str
    measured_at: datetime | None = None   # verilmezse "şimdi" (UTC)
    context_tag: str | None = Field(default=None, max_length=30)  # açlık/tokluk (ops.)
    # BR-06: 7 günden eski ölçüm zamanı için kullanıcının açık onayı gerekir.
    confirm_old_date: bool = False


class VoidRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=200)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("İptal gerekçesi boş olamaz.")
        return v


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
    bmi: float | None = None              # FR-21: yalnızca kilo ölçümünde, türetilir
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
    # Türetilmiş değerler (saklanmaz). Aynı türün bir önceki GEÇERLİ ölçümüyle karşılaştırılır.
    diff: float | None = None              # FR-22: mutlak fark (tansiyonda büyük tansiyon)
    diff_secondary: float | None = None    # FR-22: tansiyonda küçük tansiyon farkı
    diff_pct: float | None = None          # FR-22: yüzde değişim
    rate_per_hour: float | None = None     # FR-23: birim/saat
    bmi: float | None = None               # FR-21: kilo ölçümlerinde, profildeki güncel boyla


class VoidOut(ReadingOut):
    # Proje 3 · CR-12: bu iptal yüzünden kapanan uyarı sayısı (ekranda bilgi olarak gösterilir)
    closed_alerts: int = 0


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
        raise _invalid(f"{READING_LABEL[rtype]} için geçersiz birim '{body.unit}'. Beklenen: {', '.join(sorted(spec['units']))}.")

    primary = Decimal(str(body.value_primary))
    # Kan şekeri mmol/L -> mg/dL (FR-16)
    if rtype == "GLUCOSE" and body.unit == "mmol/L":
        primary = (primary * MMOL_TO_MGDL).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    lo, hi = spec["lo"], spec["hi"]
    if not (Decimal(lo) <= primary <= Decimal(hi)):
        raise _invalid(f"{READING_LABEL[rtype]} {lo}–{hi} {spec['store_unit']} arasında olmalı (girilen: {_num(primary)}).")

    secondary: Decimal | None = None
    if spec["needs_bp"]:
        if body.value_secondary is None:
            raise _invalid("Tansiyon için küçük tansiyon (diyastolik) değeri zorunludur.")
        secondary = Decimal(str(body.value_secondary))
        if not (Decimal(spec["dia_lo"]) <= secondary <= Decimal(spec["dia_hi"])):
            raise _invalid(f"Küçük tansiyon {spec['dia_lo']}–{spec['dia_hi']} mmHg arasında olmalı (girilen: {_num(secondary)}).")
        if primary <= secondary:
            raise _invalid("Büyük tansiyon (sistolik), küçük tansiyondan (diyastolik) büyük olmalıdır.")
    elif body.value_secondary is not None:
        raise _invalid(f"{READING_LABEL[rtype]} için ikinci değer girilemez (yalnızca tansiyonda kullanılır).")

    return primary, secondary, spec["store_unit"]


def bmi_value(weight_kg: float, height_cm: float | None) -> float | None:
    """FR-21: BMI = kg / m². Saklanmaz; her gösterimde güncel boyla yeniden hesaplanır."""
    if not height_cm:
        return None
    m = float(height_cm) / 100
    return round(float(weight_kg) / (m * m), 1)


def compare(prev: dict | None, cur: dict) -> dict:
    """FR-22/FR-23: önceki geçerli ölçüme göre fark, yüzde değişim ve saatlik değişim hızı."""
    if prev is None:
        return {"diff": None, "diff_secondary": None, "diff_pct": None, "rate_per_hour": None}
    p, c = float(prev["value_primary"]), float(cur["value_primary"])
    diff = round(c - p, 2)
    pct = round(diff / p * 100, 1) if p else None
    hours = (cur["measured_at"] - prev["measured_at"]).total_seconds() / 3600
    rate = round(diff / hours, 2) if hours > 0 else None
    d2 = None
    if cur.get("value_secondary") is not None and prev.get("value_secondary") is not None:
        d2 = round(float(cur["value_secondary"]) - float(prev["value_secondary"]), 2)
    return {"diff": diff, "diff_secondary": d2, "diff_pct": pct, "rate_per_hour": rate}


def _patient_height(db: Session, patient_id: int) -> float | None:
    h = db.execute(text("SELECT height_cm FROM Patients WHERE patient_id = :p"), {"p": patient_id}).scalar()
    return float(h) if h is not None else None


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
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if measured_at > now + timedelta(minutes=5):
        raise _invalid("Ölçüm zamanı gelecekte olamaz.")
    # BR-06 / FR-16: 30 günden eski ölçüm elle girilemez (yalnızca cihaz içe aktarması,
    # sonraki aşama); 7 günden eski ölçüm için kullanıcı tarihi açıkça onaylamalıdır.
    if measured_at < now - timedelta(days=MAX_MANUAL_AGE_DAYS):
        raise _invalid(f"{MAX_MANUAL_AGE_DAYS} günden eski ölçüm elle girilemez.")
    if measured_at < now - timedelta(days=CONFIRM_AGE_DAYS) and not body.confirm_old_date:
        raise _invalid(
            f"Ölçüm zamanı {CONFIRM_AGE_DAYS} günden eski. Tarih doğruysa onay kutusunu işaretleyip tekrar kaydedin."
        )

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
        unit=store_unit, measured_at=measured_at, status="ACTIVE",
        bmi=(bmi_value(float(primary), _patient_height(db, patient_id)) if body.reading_type == "WEIGHT" else None),
        triggered_alerts=alerts,
    )


_LIST_SELECT = """
    SELECT hr.reading_id, hr.patient_id, hr.reading_type, hr.value_primary, hr.value_secondary,
           hr.unit, hr.measured_at, hr.source, hr.context_tag, hr.status, hr.void_reason,
           hr.entered_by_user_id, u.full_name AS entered_by_name
    FROM HealthReadings hr
    JOIN Users u ON u.user_id = hr.entered_by_user_id
"""


@router.get("/patients/{patient_id}/readings", response_model=list[ReadingOut])
def list_readings(
    patient_id: int,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    days: int = Query(default=7, ge=1, le=3650),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    reading_type: str | None = Query(default=None),
):
    """FR-45: 7/30/90 gün (days) veya özel aralık (from/to, YYYY-AA-GG) için geçmiş.

    İsteğe bağlı `reading_type` ile yalnızca bir türün ölçümleri döner.

    Her satırda FR-22/FR-23 fark, yüzde ve hız değerleri; kiloda FR-21 BMI bulunur.
    İptal edilen (VOIDED) kayıtlar listede görünür ama karşılaştırmaya katılmaz (FR-20).
    """
    access = _require(get_access(db, patient_id, user.user_id))
    if not access.can_view_readings:
        raise _deny(db, request, user, patient_id, "ölçüm görüntüleme")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if date_from or date_to:
        start = datetime.combine(date_from, time.min) if date_from else now - timedelta(days=3650)
        end = datetime.combine(date_to, time.max) if date_to else now + timedelta(days=1)
        if start > end:
            raise _invalid("Başlangıç tarihi bitiş tarihinden sonra olamaz.")
    else:
        start, end = now - timedelta(days=days), now + timedelta(days=1)

    if reading_type is not None and reading_type not in READING_TYPES:
        raise _invalid(f"Geçersiz ölçüm türü. Beklenen: {', '.join(READING_TYPES)}.")
    # Ekran türleri tek tek gösterdiği için tür filtresi verilebilir (yalnızca o tür çekilir).
    type_filter = " AND hr.reading_type = :rt" if reading_type else ""
    rows = [
        dict(r)
        for r in db.execute(
            text(
                _LIST_SELECT
                + " WHERE hr.patient_id = :pid AND hr.measured_at >= :start AND hr.measured_at <= :end"
                + type_filter
                + " ORDER BY hr.measured_at ASC, hr.reading_id ASC"
            ),
            {"pid": patient_id, "start": start, "end": end, "rt": reading_type},
        ).mappings().all()
    ]

    # Dönemin ilk ölçümü de karşılaştırılabilsin diye her türün dönem öncesi son geçerli ölçümü.
    # Her tür için tek satırlık indeks taraması (idx_hr_patient_type_time, geriye doğru).
    prev_by_type: dict[str, dict] = {}
    prev_sql = " UNION ALL ".join(
        f"""(SELECT reading_type, value_primary, value_secondary, measured_at FROM HealthReadings
             WHERE patient_id = :pid AND reading_type = '{t}' AND status = 'ACTIVE' AND measured_at < :start
             ORDER BY measured_at DESC LIMIT 1)"""
        for t in (READING_TYPES if reading_type is None else (reading_type,))
    )
    for r in db.execute(text(prev_sql), {"pid": patient_id, "start": start}).mappings().all():
        prev_by_type[r["reading_type"]] = dict(r)

    height = _patient_height(db, patient_id)
    out: list[ReadingOut] = []
    for r in rows:
        extra = {"diff": None, "diff_secondary": None, "diff_pct": None, "rate_per_hour": None}
        if r["status"] == "ACTIVE":
            extra = compare(prev_by_type.get(r["reading_type"]), r)
            prev_by_type[r["reading_type"]] = r
        bmi = bmi_value(float(r["value_primary"]), height) if r["reading_type"] == "WEIGHT" else None
        out.append(ReadingOut(**r, **extra, bmi=bmi))
    out.reverse()  # en yeni önce (ekranların beklediği sıra)
    return out


@router.post("/readings/{reading_id}/void", response_model=VoidOut)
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
    closed = _close_alerts_of_voided(db, reading_id, reading["patient_id"], user.user_id, request)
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
    return VoidOut(**row, closed_alerts=closed)


def _close_alerts_of_voided(db: Session, reading_id: int, patient_id: int, user_id: int,
                            request: Request) -> int:
    """Proje 3 · CR-12: iptal edilen ölçümün oluşturduğu açık uyarıyı kapatır.

    Uyarı, onu tetikleyen ölçümlerin HEPSİ iptal edildiyse kapanır (READING_VOIDED).
    Hâlâ geçerli bir tetikleyici ölçüm varsa (ör. aynı kural 3 kez tetiklendi, biri iptal
    edildi) uyarı açık kalır: gerçek bir yüksek değer gizlenmez. Kapatan kişi olarak
    ölçümü iptal eden kullanıcı yazılır (chk_al_resolved). Kapanış AuditLogs'a yazılır;
    ölçüm değeri yazılmaz (BR-31).
    """
    alerts = db.execute(
        text(
            """
            SELECT alert_id, triggering_reading_id, evidence_reading_ids FROM Alerts
            WHERE patient_id = :pid AND status <> 'RESOLVED'
              AND (triggering_reading_id = :rid OR JSON_CONTAINS(evidence_reading_ids, CAST(:rid AS JSON)))
            FOR UPDATE
            """
        ),
        {"pid": patient_id, "rid": reading_id},
    ).mappings().all()

    closed = 0
    for a in alerts:
        ev = a["evidence_reading_ids"]
        ids = json.loads(ev) if isinstance(ev, (str, bytes)) else (ev or [])
        if a["triggering_reading_id"] is not None and a["triggering_reading_id"] not in ids:
            ids.append(a["triggering_reading_id"])
        still_valid = db.execute(
            text("SELECT COUNT(*) FROM HealthReadings WHERE reading_id IN :ids AND status <> 'VOIDED'")
            .bindparams(bindparam("ids", expanding=True)),
            {"ids": ids},
        ).scalar()
        if still_valid:
            continue
        db.execute(
            text(
                """
                UPDATE Alerts SET status = 'RESOLVED', resolution_action = 'READING_VOIDED',
                       reviewed_by_user_id = :uid, reviewed_at = UTC_TIMESTAMP(),
                       review_note = 'Uyarıyı oluşturan ölçüm iptal edildi; uyarı sistem tarafından kapatıldı.'
                WHERE alert_id = :aid
                """
            ),
            {"uid": user_id, "aid": a["alert_id"]},
        )
        log_action(
            db, "ALERT_RESOLVED", "SUCCESS", user_id=user_id, patient_id=patient_id,
            entity_type="Alerts", entity_id=a["alert_id"],
            ip_address=request.client.host if request.client else None,
            details="tetikleyen ölçüm iptal edildi (READING_VOIDED)",
        )
        closed += 1
    return closed
