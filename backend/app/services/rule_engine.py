"""Kural motoru (DC-08).

Yeni bir ölçüm kaydedildikten sonra hastanın AKTİF kurallarını değerlendirir ve
gerekirse uyarı (Alerts) üretir. Yapay zekâ bu süreçte yer almaz; aynı girdi her
zaman aynı sonucu verir (FR-28).

Kullanım (ölçüm ekleme kodunda, ölçüm INSERT edildikten hemen sonra):

    from app.services.rule_engine import evaluate_reading
    alert_ids = evaluate_reading(db, reading_id)
    db.commit()          # ölçüm + uyarı aynı işlemde kalıcı olur

Uygulanan SRS kuralları:
- BR-13 / FR-27: Yalnızca approval_status = ACTIVE kurallar uyarı üretir.
- FR-24: TREND -> son N geçerli ölçüm kesin artan / azalan.
- FR-20: İptal edilmiş (VOIDED) ölçümler değerlendirmeye katılmaz.
- BR-17: Aynı ölçüm türü, kural türü ve YÖN için hastaya özel kural varsa sistem geneli kural
  çalışmaz. Yön: eşikte üst sınır (>, >=) / alt sınır (<, <=) ve ölçülen alan (ör. büyük/küçük
  tansiyon); trendde artış / azalış. Böylece hastaya "düşük şeker" sınırı yazılınca sistemin
  "yüksek şeker" eşiği devre dışı kalmaz (Proje 3).
- FR-29 / BR-14: Uyarıya kural no, sürüm, önem, tetikleyen ölçüm, pencere ve kanıt
  ölçümler yazılır. THRESHOLD'da kanıt yalnızca tetikleyen ölçümdür.
- FR-30 / BR-18: Aynı hasta + kural için RESOLVED olmayan uyarı varsa yenisi açılmaz;
  occurrence_count artar, last_occurrence_at güncellenir, yeni kanıtlar eklenir.
- BR-15: URGENT uyarı metni "müdahale garantisi vermez" ifadesini içerir.

MVP kapsamı (Toplantı 1): THRESHOLD ve TREND. Diğer kural türleri (RATE_OF_CHANGE,
MISSING_DATA, REPEATED_PATTERN) sonraki aşamadadır; bu türlerdeki kurallar atlanır.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.audit import log_action

SUPPORTED_KINDS = ("THRESHOLD", "TREND")
URGENT_NOTE = "Bu uyarı müdahale garantisi vermez; acil durumda 112'yi arayın."

_OPERATORS = {
    ">=": lambda a, b: a >= b,
    ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b,
    "<": lambda a, b: a < b,
    "==": lambda a, b: a == b,
}

_TYPE_LABELS = {
    "GLUCOSE": "Kan şekeri",
    "BP": "Tansiyon",
    "HEART_RATE": "Nabız",
    "SPO2": "SpO2",
    "TEMPERATURE": "Vücut ısısı",
    "WEIGHT": "Kilo",
}


class InvalidRuleParams(ValueError):
    """Kuralın condition_params alanı beklenen biçimde değil."""


# ---------------------------------------------------------------- saf fonksiyonlar
# Veritabanı kullanmaz; birim testleri doğrudan bunları dener.
def _field_value(primary: Decimal | float, secondary: Decimal | float | None, params: dict) -> Decimal:
    """Tansiyonda {"field": "diastolic"} verilirse küçük tansiyon, aksi hâlde birincil değer."""
    field = params.get("field", "primary")
    if field in ("primary", "systolic"):
        return Decimal(str(primary))
    if field == "diastolic":
        if secondary is None:
            raise InvalidRuleParams("diastolic alanı yalnızca tansiyon ölçümünde vardır.")
        return Decimal(str(secondary))
    raise InvalidRuleParams(f"Bilinmeyen alan: {field}")


def check_threshold(value: Decimal | float, params: dict) -> bool:
    """{"operator": ">=", "value": 250} -> value >= 250 mi?"""
    op = params.get("operator")
    if op not in _OPERATORS or "value" not in params:
        raise InvalidRuleParams(f"Geçersiz eşik parametresi: {params}")
    return _OPERATORS[op](Decimal(str(value)), Decimal(str(params["value"])))


def trend_size(params: dict) -> int:
    n = params.get("n")
    if not isinstance(n, int) or isinstance(n, bool) or n < 2:
        raise InvalidRuleParams(f"TREND için n >= 2 tam sayı olmalı: {params}")
    if params.get("direction") not in ("increasing", "decreasing"):
        raise InvalidRuleParams(f"TREND için direction 'increasing' veya 'decreasing' olmalı: {params}")
    return n


def check_trend(values: Sequence[Decimal | float], params: dict) -> bool:
    """Değerler (eskiden yeniye) kesin artan / azalan mı? (FR-24)

    [100, 105, 111] -> artış var; [100, 105, 103] -> yok.
    """
    n = trend_size(params)
    if len(values) < n:
        return False
    last = [Decimal(str(v)) for v in values[-n:]]
    pairs = zip(last, last[1:])
    if params["direction"] == "increasing":
        return all(b > a for a, b in pairs)
    return all(b < a for a, b in pairs)


# ---------------------------------------------------------------- veritabanı
@dataclass(frozen=True)
class _Reading:
    reading_id: int
    patient_id: int
    reading_type: str
    value_primary: Decimal
    value_secondary: Decimal | None
    unit: str
    measured_at: datetime


@dataclass(frozen=True)
class _Rule:
    rule_id: int
    patient_id: int | None
    name: str
    rule_kind: str
    params: dict
    severity: str
    version: int


def _load_reading(db: Session, reading_id: int) -> _Reading | None:
    row = db.execute(
        text(
            """
            SELECT reading_id, patient_id, reading_type, value_primary, value_secondary, unit, measured_at
            FROM HealthReadings WHERE reading_id = :id AND status = 'ACTIVE'
            """
        ),
        {"id": reading_id},
    ).mappings().first()
    return _Reading(**row) if row else None


def _load_rules(db: Session, reading: _Reading) -> list[_Rule]:
    """Ölçüme uygulanacak ACTIVE kurallar; hastaya özel kural genel kuralı geçersiz kılar (BR-17)."""
    rows = db.execute(
        text(
            """
            SELECT rule_id, patient_id, name, rule_kind, condition_params, severity, version
            FROM AlertRules
            WHERE approval_status = 'ACTIVE'
              AND reading_type = :rtype
              AND (patient_id IS NULL OR patient_id = :pid)
            ORDER BY rule_id
            """
        ),
        {"rtype": reading.reading_type, "pid": reading.patient_id},
    ).mappings().all()

    rules = []
    for r in rows:
        params = r["condition_params"]
        if isinstance(params, (str, bytes)):
            params = json.loads(params)
        rules.append(_Rule(r["rule_id"], r["patient_id"], r["name"], r["rule_kind"], params, r["severity"], r["version"]))

    overridden = {_override_key(r) for r in rules if r.patient_id is not None}
    return [
        r for r in rules
        if r.rule_kind in SUPPORTED_KINDS
        and (r.patient_id is not None or _override_key(r) not in overridden)
    ]


def _override_key(rule: _Rule) -> tuple:
    """BR-17: hastaya özel kuralın hangi genel kuralın yerine geçtiğini belirler.

    Yalnızca aynı türde ve aynı YÖNDE olan genel kural devre dışı kalır. Örneğin hastaya
    "kan şekeri <= 70" (alt sınır) yazılması, sistemin "kan şekeri >= 250" (üst sınır)
    eşiğini kapatmaz; "kan şekeri >= 300" ise kapatır (hastaya özel üst sınır).
    """
    params = rule.params if isinstance(rule.params, dict) else {}
    if rule.rule_kind == "THRESHOLD":
        op = params.get("operator")
        direction = "high" if op in (">", ">=") else "low" if op in ("<", "<=") else str(op)
        field = params.get("field", "primary")
        field = "primary" if field == "systolic" else field
        return (rule.rule_kind, direction, field)
    if rule.rule_kind == "TREND":
        return (rule.rule_kind, params.get("direction"), params.get("field", "primary"))
    return (rule.rule_kind,)


def _trend_window(db: Session, reading: _Reading, n: int) -> list[_Reading]:
    """Yeni ölçüm dahil, ona kadarki son n GEÇERLİ ölçüm (eskiden yeniye)."""
    rows = db.execute(
        text(
            """
            SELECT reading_id, patient_id, reading_type, value_primary, value_secondary, unit, measured_at
            FROM HealthReadings
            WHERE patient_id = :pid AND reading_type = :rtype AND status = 'ACTIVE'
              AND (measured_at < :at OR (measured_at = :at AND reading_id <= :id))
            ORDER BY measured_at DESC, reading_id DESC
            LIMIT :n
            """
        ),
        {"pid": reading.patient_id, "rtype": reading.reading_type, "at": reading.measured_at,
         "id": reading.reading_id, "n": n},
    ).mappings().all()
    return [_Reading(**r) for r in reversed(rows)]


def _fmt(value: Decimal) -> str:
    return f"{value.normalize():f}"


# Hastaya gösterilen mesaj sade olmalı: kural adı ("TEST - ...") ve teknik koşul
# metni yazılmaz (Toplantı 2 geri bildirimi). Kural bilgisi uyarının rule_id ve
# evidence alanlarında zaten saklanıyor.
_POSSESSIVE = {
    "GLUCOSE": "Kan şekeriniz",
    "BP": "Tansiyonunuz",
    "HEART_RATE": "Nabzınız",
    "SPO2": "Oksijen düzeyiniz (SpO2)",
    "TEMPERATURE": "Vücut ısınız",
    "WEIGHT": "Kilonuz",
}
_DIRECTION_WORD = {">=": "yüksek", ">": "yüksek", "<=": "düşük", "<": "düşük"}


def _has_active_doctor(db: Session, patient_id: int) -> bool:
    return db.execute(
        text(
            "SELECT 1 FROM PatientAssignments WHERE patient_id = :pid "
            "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE' LIMIT 1"
        ),
        {"pid": patient_id},
    ).first() is not None


def _message(db: Session, rule: _Rule, reading: _Reading, evidence: list[_Reading]) -> str:
    subject = _POSSESSIVE.get(reading.reading_type, _TYPE_LABELS.get(reading.reading_type, reading.reading_type))
    if rule.rule_kind == "THRESHOLD":
        shown = _fmt(reading.value_primary)
        if reading.value_secondary is not None:
            shown += f"/{_fmt(reading.value_secondary)}"
        word = _DIRECTION_WORD.get(rule.params.get("operator"), "dikkat gerektiren düzeyde")
        msg = f"{subject} {word} ölçüldü ({shown} {reading.unit})."
    else:
        verb = "yükseliyor" if rule.params["direction"] == "increasing" else "düşüyor"
        values = " → ".join(_fmt(e.value_primary) for e in evidence)
        msg = f"{subject} art arda {len(evidence)} ölçümde {verb} ({values} {reading.unit})."
    if _has_active_doctor(db, reading.patient_id):
        msg += " Doktorunuz bilgilendirildi."
    if rule.severity == "URGENT":
        msg += " " + URGENT_NOTE
    return msg[:500]


def _is_worse(rule: _Rule, reading: _Reading, open_alert) -> bool:
    """CR-12: yeni ölçüm açık uyarıyı tetikleyen ölçümden daha mı kötü?

    Eşik: üst sınırda (> / >=) daha yüksek, alt sınırda (< / <=) daha düşük değer kötüleşmedir;
    tansiyonda kuralın baktığı alan (büyük / küçük) karşılaştırılır. Trend: kuralın yeniden
    tetiklenmesi eğilimin sürdüğü anlamına gelir; mesaj son ölçümleri göstersin diye kötüleşme
    sayılır. Tetikleyen ölçüm bulunamazsa (ör. silinmiş) yeni ölçüm esas alınır.
    """
    if rule.rule_kind == "TREND":
        return True
    if open_alert["trig_primary"] is None:
        return True
    new = _field_value(reading.value_primary, reading.value_secondary, rule.params)
    old = _field_value(open_alert["trig_primary"], open_alert["trig_secondary"], rule.params)
    op = rule.params.get("operator")
    if op in (">", ">="):
        return new > old
    if op in ("<", "<="):
        return new < old
    return False


def _refresh_worsened_alert(db: Session, rule: _Rule, reading: _Reading, evidence: list[_Reading], alert_id: int) -> None:
    """CR-12: kötüleşen açık uyarıda mesaj son (daha kötü) değeri gösterir ve uyarı herkes için
    yeniden "yeni" görünür (AlertSeen kayıtları silinir; rozet ve listede yeniden sayılır).

    Uyarının durumu geriye alınmaz (aşama atlanamaz / geri dönülmez kuralı): doktor "Ele al"
    dediyse uyarı onda (UNDER_REVIEW, reviewed_by_user_id) kalır, yalnızca "görülmedi" olur.
    Denetim kaydına ölçüm değeri yazılmaz (yalnızca ölçüm numarası).
    """
    db.execute(
        text("UPDATE Alerts SET message = :msg, triggering_reading_id = :trig WHERE alert_id = :aid"),
        {"msg": _message(db, rule, reading, evidence), "trig": reading.reading_id, "aid": alert_id},
    )
    db.execute(text("DELETE FROM AlertSeen WHERE alert_id = :aid"), {"aid": alert_id})
    log_action(
        db, "ALERT_WORSENED", "SUCCESS", patient_id=reading.patient_id,
        entity_type="Alerts", entity_id=alert_id,
        details=f"sistem: kural #{rule.rule_id}, yeni tetikleyen ölçüm #{reading.reading_id}; görüldü bilgisi sıfırlandı",
    )


def _upsert_alert(db: Session, rule: _Rule, reading: _Reading, evidence: list[_Reading]) -> int:
    """BR-18: açık uyarı varsa güncelle, yoksa yeni uyarı aç. Uyarı kimliğini döner.

    CR-12: açık uyarı daha kötü bir değerle yeniden tetiklenirse mesaj o değere güncellenir ve
    uyarı herkes için yeniden "yeni" görünür (bkz. _refresh_worsened_alert).
    """
    evidence_ids = [e.reading_id for e in evidence]
    window_start = evidence[0].measured_at
    window_end = evidence[-1].measured_at

    open_alert = db.execute(
        text(
            """
            SELECT a.alert_id, a.evidence_reading_ids, a.window_start, a.window_end, a.status,
                   h.value_primary AS trig_primary, h.value_secondary AS trig_secondary
            FROM Alerts a
            LEFT JOIN HealthReadings h ON h.reading_id = a.triggering_reading_id
            WHERE a.patient_id = :pid AND a.rule_id = :rid AND a.status <> 'RESOLVED'
            ORDER BY a.alert_id DESC LIMIT 1
            FOR UPDATE OF a
            """
        ),
        {"pid": reading.patient_id, "rid": rule.rule_id},
    ).mappings().first()

    if open_alert:
        old = open_alert["evidence_reading_ids"]
        old_ids = json.loads(old) if isinstance(old, (str, bytes)) else (old or [])
        merged = old_ids + [i for i in evidence_ids if i not in old_ids]
        db.execute(
            text(
                """
                UPDATE Alerts
                SET occurrence_count = occurrence_count + 1,
                    last_occurrence_at = UTC_TIMESTAMP(),
                    evidence_reading_ids = :ev,
                    window_start = LEAST(window_start, :ws),
                    window_end = GREATEST(window_end, :we)
                WHERE alert_id = :aid
                """
            ),
            {"ev": json.dumps(merged), "ws": window_start, "we": window_end, "aid": open_alert["alert_id"]},
        )
        if _is_worse(rule, reading, open_alert):
            _refresh_worsened_alert(db, rule, reading, evidence, open_alert["alert_id"])
        return open_alert["alert_id"]

    # FR-33: uyarı önce NEW olarak oluşturulur. Uygulama içi bildirim (Uyarı Merkezi) aynı
    # anda yapıldığı için sistem durumu hemen NOTIFIED'a geçirir ve her iki olayı da
    # "sistem" (user_id = NULL) adına AuditLogs'a yazar. E-posta bildirimi sonraki aşamada.
    result = db.execute(
        text(
            """
            INSERT INTO Alerts
                (patient_id, rule_id, triggering_reading_id, evidence_reading_ids, rule_version, severity,
                 status, message, window_start, window_end, occurrence_count, last_occurrence_at,
                 notification_status)
            VALUES
                (:pid, :rid, :trig, :ev, :ver, :sev,
                 'NEW', :msg, :ws, :we, 1, UTC_TIMESTAMP(), 'PENDING')
            """
        ),
        {
            "pid": reading.patient_id, "rid": rule.rule_id, "trig": reading.reading_id,
            "ev": json.dumps(evidence_ids), "ver": rule.version, "sev": rule.severity,
            "msg": _message(db, rule, reading, evidence), "ws": window_start, "we": window_end,
        },
    )
    alert_id = result.lastrowid
    log_action(
        db, "ALERT_CREATED", "SUCCESS", patient_id=reading.patient_id,
        entity_type="Alerts", entity_id=alert_id,
        details=f"sistem: kural #{rule.rule_id} v{rule.version} ({rule.severity}) -> NEW",
    )
    db.execute(
        text(
            """
            UPDATE Alerts SET status = 'NOTIFIED', notification_status = 'SENT', notified_at = UTC_TIMESTAMP()
            WHERE alert_id = :aid AND status = 'NEW'
            """
        ),
        {"aid": alert_id},
    )
    log_action(
        db, "ALERT_NOTIFIED", "SUCCESS", patient_id=reading.patient_id,
        entity_type="Alerts", entity_id=alert_id,
        details="sistem: NEW -> NOTIFIED (uygulama içi bildirim)",
    )
    return alert_id


def evaluate_reading(db: Session, reading_id: int) -> list[int]:
    """Ölçümü aktif kurallara göre değerlendirir; oluşturulan veya güncellenen uyarı kimliklerini döner.

    Commit ETMEZ: çağıran kod ölçümle birlikte tek seferde commit eder.
    Geçersiz parametreli bir kural diğer kuralları engellemez; o kural atlanır.
    """
    reading = _load_reading(db, reading_id)
    if reading is None:  # bulunamadı veya VOIDED (FR-20)
        return []

    alert_ids: list[int] = []
    for rule in _load_rules(db, reading):
        try:
            if rule.rule_kind == "THRESHOLD":
                value = _field_value(reading.value_primary, reading.value_secondary, rule.params)
                if not check_threshold(value, rule.params):
                    continue
                evidence = [reading]
            else:  # TREND
                window = _trend_window(db, reading, trend_size(rule.params))
                values = [_field_value(r.value_primary, r.value_secondary, rule.params) for r in window]
                if len(window) < rule.params["n"] or not check_trend(values, rule.params):
                    continue
                evidence = window
        except InvalidRuleParams:
            continue
        alert_ids.append(_upsert_alert(db, rule, reading, evidence))
    return alert_ids
