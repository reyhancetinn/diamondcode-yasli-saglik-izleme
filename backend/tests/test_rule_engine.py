"""DC-08: kural motoru testleri.

Saf fonksiyon testleri veritabanı gerektirmez. Veritabanı testlerinde her test kendi
kurallarını ve ölçümlerini ekler; test bitince hepsi geri alınır (conftest.db).
Seed'deki kurallar bu testlerin sonucunu etkilemesin diye test başında RETIRED yapılır.
"""
import itertools
import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from app.services.rule_engine import (
    InvalidRuleParams,
    check_threshold,
    check_trend,
    evaluate_reading,
)

PATIENT = 1          # seed: Demo Hasta
ENTERED_BY = 3       # seed: hastanın kendi kullanıcı kimliği
DOCTOR = 2           # seed: Demo Doktor
_clock = itertools.count()


# ================================================================ saf fonksiyonlar
@pytest.mark.parametrize(
    "value,op,limit,expected",
    [(260, ">=", 250, True), (250, ">=", 250, True), (240, ">=", 250, False),
     (251, ">", 250, True), (250, ">", 250, False), (80, "<", 90, True),
     (90, "<=", 90, True), (91, "<=", 90, False), (100, "==", 100, True)],
)
def test_check_threshold(value, op, limit, expected):
    assert check_threshold(value, {"operator": op, "value": limit}) is expected


def test_check_trend_matches_srs_examples():
    # FR-24 kabul ölçütü: [100,105,111] N=3 artış; [100,105,103] trend yok
    inc = {"n": 3, "direction": "increasing"}
    assert check_trend([100, 105, 111], inc)
    assert not check_trend([100, 105, 103], inc)


def test_check_trend_decreasing_and_equal_values():
    dec = {"n": 3, "direction": "decreasing"}
    assert check_trend([120, 110, 95], dec)
    assert not check_trend([120, 120, 95], dec)          # "kesin" azalan değil
    assert not check_trend([100, 100, 100], {"n": 3, "direction": "increasing"})


def test_check_trend_needs_enough_values():
    assert not check_trend([100, 105], {"n": 3, "direction": "increasing"})


def test_evaluation_is_deterministic():
    # FR-28: aynı girdiyle 100 tekrarda aynı çıktı
    inc = {"n": 3, "direction": "increasing"}
    assert {check_trend([100, 105, 111], inc) for _ in range(100)} == {True}
    assert {check_threshold(260, {"operator": ">=", "value": 250}) for _ in range(100)} == {True}


@pytest.mark.parametrize(
    "params",
    [{"operator": "~", "value": 1}, {"operator": ">="}, {}],
)
def test_invalid_threshold_params_raise(params):
    with pytest.raises(InvalidRuleParams):
        check_threshold(100, params)


@pytest.mark.parametrize(
    "params",
    [{"n": 1, "direction": "increasing"}, {"n": "3", "direction": "increasing"}, {"n": 3, "direction": "yukari"}],
)
def test_invalid_trend_params_raise(params):
    with pytest.raises(InvalidRuleParams):
        check_trend([1, 2, 3], params)


# ================================================================ veritabanı yardımcıları
@pytest.fixture
def db(db):
    """Seed kurallarını bu testler için devre dışı bırakır (test bitince geri alınır)."""
    db.execute(text("UPDATE AlertRules SET approval_status = 'RETIRED'"))
    return db


def add_rule(db, *, kind="THRESHOLD", params=None, severity="WARNING", reading_type="GLUCOSE",
             status="ACTIVE", patient_id=None, name=None, version=1):
    params = params or {"operator": ">=", "value": 250}
    approved = status in ("CLINICALLY_VALIDATED", "ACTIVE")
    result = db.execute(
        text(
            """
            INSERT INTO AlertRules (patient_id, created_by_user_id, approved_by_user_id, name, reading_type,
                rule_kind, condition_params, severity, approval_status, source_reference, version, approved_at)
            VALUES (:pid, :doc, :appr, :name, :rtype, :kind, :params, :sev, :status, :src, :ver, :at)
            """
        ),
        {
            "pid": patient_id, "doc": DOCTOR, "appr": DOCTOR if approved else None,
            "name": name or f"TEST {kind} {next(_clock)}", "rtype": reading_type, "kind": kind,
            "params": json.dumps(params), "sev": severity, "status": status,
            "src": "TEST KURALI - klinik değildir" if approved else None, "ver": version,
            "at": datetime(2026, 12, 1) if approved else None,
        },
    )
    return result.lastrowid


def add_reading(db, value, *, reading_type="GLUCOSE", unit="mg/dL", secondary=None,
                patient_id=PATIENT, status="ACTIVE", evaluate=True):
    """Ölçüm ekler (her biri bir öncekinden 1 dk sonra) ve istenirse motoru çalıştırır."""
    measured = datetime(2027, 1, 1) + timedelta(minutes=next(_clock))
    result = db.execute(
        text(
            """
            INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary,
                value_secondary, unit, measured_at, source, status, void_reason)
            VALUES (:pid, :by, :rtype, :v, :v2, :unit, :at, 'MANUAL', :status, :reason)
            """
        ),
        {"pid": patient_id, "by": ENTERED_BY, "rtype": reading_type, "v": value, "v2": secondary,
         "unit": unit, "at": measured, "status": status,
         "reason": "yanlış giriş" if status == "VOIDED" else None},
    )
    rid = result.lastrowid
    return (rid, evaluate_reading(db, rid)) if evaluate else (rid, None)


def alerts_for(db, rule_id):
    rows = db.execute(text("SELECT * FROM Alerts WHERE rule_id = :r ORDER BY alert_id"), {"r": rule_id})
    out = []
    for row in rows.mappings():
        a = dict(row)
        ev = a["evidence_reading_ids"]
        a["evidence_reading_ids"] = json.loads(ev) if isinstance(ev, (str, bytes)) else ev
        out.append(a)
    return out


def make_patient(db):
    uid = db.execute(
        text("INSERT INTO Users (role_id, email, password_hash, full_name, is_active) "
             "SELECT role_id, :e, 'x', 'İkinci Hasta', 1 FROM Roles WHERE role_name = 'HASTA'"),
        {"e": f"hasta{next(_clock)}@test.local"},
    ).lastrowid
    return db.execute(
        text("INSERT INTO Patients (user_id, birth_date, height_cm, kvkk_consent_at) "
             "VALUES (:u, '1950-01-01', 170, UTC_TIMESTAMP())"),
        {"u": uid},
    ).lastrowid


# ================================================================ eşik (THRESHOLD)
def test_threshold_creates_alert_with_required_fields(db):
    rule = add_rule(db, version=3)
    rid, ids = add_reading(db, 260)
    assert len(ids) == 1
    [a] = alerts_for(db, rule)
    assert a["patient_id"] == PATIENT
    assert a["severity"] == "WARNING"
    assert a["rule_version"] == 3                      # FR-29
    assert a["triggering_reading_id"] == rid
    assert a["evidence_reading_ids"] == [rid]          # eşikte yalnızca tetikleyen ölçüm
    assert a["window_start"] == a["window_end"]
    assert a["status"] == "NOTIFIED"
    assert a["occurrence_count"] == 1
    assert "260" in a["message"]


def test_patient_message_is_plain_language(db):
    # Toplantı 2 geri bildirimi: hastaya kural adı ("TEST") ve teknik koşul gösterilmez
    rule = add_rule(db)
    add_reading(db, 260)
    [a] = alerts_for(db, rule)
    assert a["message"].startswith("Kan şekeriniz yüksek ölçüldü (260 mg/dL).")
    assert "TEST" not in a["message"] and "koşul" not in a["message"] and ">=" not in a["message"]


def test_message_mentions_doctor_only_when_one_is_assigned(db):
    rule = add_rule(db)
    add_reading(db, 260)                                  # seed: hastaya doktor atanmış
    add_reading(db, 280, patient_id=make_patient(db))     # yeni hastanın doktoru yok
    with_doc, without_doc = alerts_for(db, rule)
    assert with_doc["message"].endswith("Doktorunuz bilgilendirildi.")
    assert "Doktorunuz" not in without_doc["message"]


def test_low_threshold_says_low(db):
    rule = add_rule(db, reading_type="SPO2", params={"operator": "<", "value": 90})
    add_reading(db, 85, reading_type="SPO2", unit="%")
    [a] = alerts_for(db, rule)
    assert a["message"].startswith("Oksijen düzeyiniz (SpO2) düşük ölçüldü (85 %).")


def test_threshold_not_met_creates_no_alert(db):
    rule = add_rule(db)
    _, ids = add_reading(db, 240)
    assert ids == [] and alerts_for(db, rule) == []


@pytest.mark.parametrize("status", ["DRAFT", "CLINICALLY_VALIDATED", "RETIRED"])
def test_only_active_rules_produce_alerts(db, status):
    # BR-13 / FR-27: DRAFT veya RETIRED kural hiçbir zaman uyarı üretmez
    rule = add_rule(db, status=status)
    add_reading(db, 400)
    assert alerts_for(db, rule) == []


def test_voided_reading_is_not_evaluated(db):
    rule = add_rule(db)
    _, ids = add_reading(db, 400, status="VOIDED")
    assert ids == [] and alerts_for(db, rule) == []


def test_rule_for_other_reading_type_is_ignored(db):
    rule = add_rule(db, reading_type="HEART_RATE", params={"operator": ">", "value": 100})
    add_reading(db, 400)                                # kan şekeri
    assert alerts_for(db, rule) == []


def test_bp_threshold_can_use_diastolic(db):
    rule = add_rule(db, reading_type="BP", params={"operator": ">=", "value": 100, "field": "diastolic"})
    add_reading(db, 150, reading_type="BP", unit="mmHg", secondary=95)
    assert alerts_for(db, rule) == []
    add_reading(db, 150, reading_type="BP", unit="mmHg", secondary=105)
    [a] = alerts_for(db, rule)
    assert "150/105" in a["message"]


def test_urgent_message_contains_disclaimer(db):
    # BR-15
    rule = add_rule(db, severity="URGENT")
    add_reading(db, 300)
    [a] = alerts_for(db, rule)
    assert "müdahale garantisi vermez" in a["message"]


def test_invalid_rule_is_skipped_without_blocking_others(db):
    bad = add_rule(db, params={"operator": "??", "value": 1})
    good = add_rule(db)
    _, ids = add_reading(db, 300)
    assert alerts_for(db, bad) == []
    assert len(alerts_for(db, good)) == 1 and len(ids) == 1


# ================================================================ trend (TREND)
def test_trend_increasing_creates_alert_with_all_evidence(db):
    rule = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"}, severity="INFO")
    r1, _ = add_reading(db, 100)
    r2, _ = add_reading(db, 105)
    r3, ids = add_reading(db, 111)
    assert len(ids) == 1
    [a] = alerts_for(db, rule)
    assert a["evidence_reading_ids"] == [r1, r2, r3]   # FR-29: değerlendirilen tüm ölçümler
    assert a["triggering_reading_id"] == r3
    assert a["window_start"] < a["window_end"]
    assert "100 → 105 → 111" in a["message"]


def test_trend_not_strictly_increasing_creates_no_alert(db):
    rule = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"})
    for v in (100, 105, 103):
        add_reading(db, v)
    assert alerts_for(db, rule) == []


def test_trend_decreasing(db):
    rule = add_rule(db, kind="TREND", params={"n": 3, "direction": "decreasing"})
    for v in (130, 120, 110):
        add_reading(db, v)
    assert len(alerts_for(db, rule)) == 1


def test_trend_skips_voided_readings(db):
    # FR-20: iptal edilen 500 değeri trende katılmaz
    rule = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"})
    r1, _ = add_reading(db, 100)
    add_reading(db, 500, status="VOIDED")
    r3, _ = add_reading(db, 105)
    r4, _ = add_reading(db, 111)
    [a] = alerts_for(db, rule)
    assert a["evidence_reading_ids"] == [r1, r3, r4]


def test_trend_with_too_few_readings_creates_no_alert(db):
    # Seed'deki eski ölçümler bu testi etkilemesin diye yeni bir hasta kullanılır.
    other = make_patient(db)
    rule = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"})
    add_reading(db, 100, patient_id=other)
    add_reading(db, 110, patient_id=other)
    assert alerts_for(db, rule) == []


# ================================================================ tekrarlı uyarı (BR-18 / FR-30)
def test_three_triggers_make_one_alert_with_counter_three(db):
    rule = add_rule(db)
    r1, _ = add_reading(db, 260)
    r2, _ = add_reading(db, 270)
    r3, _ = add_reading(db, 280)
    [a] = alerts_for(db, rule)
    assert a["occurrence_count"] == 3
    assert a["evidence_reading_ids"] == [r1, r2, r3]   # yeni kanıtlar eklenir
    # CR-12: değer her seferinde kötüleştiği için tetikleyen ölçüm en kötü (son) değer olur
    assert a["triggering_reading_id"] == r3


def test_new_alert_after_resolved(db):
    rule = add_rule(db)
    add_reading(db, 260)
    db.execute(
        text("UPDATE Alerts SET status = 'RESOLVED', reviewed_by_user_id = :d, reviewed_at = UTC_TIMESTAMP() "
             "WHERE rule_id = :r"),
        {"d": DOCTOR, "r": rule},
    )
    add_reading(db, 270)
    alerts = alerts_for(db, rule)
    assert len(alerts) == 2
    assert alerts[1]["status"] == "NOTIFIED" and alerts[1]["occurrence_count"] == 1


def test_open_alert_of_one_rule_does_not_block_another_rule(db):
    a = add_rule(db, params={"operator": ">=", "value": 250})
    b = add_rule(db, params={"operator": ">=", "value": 200}, severity="INFO")
    add_reading(db, 260)
    assert len(alerts_for(db, a)) == 1 and len(alerts_for(db, b)) == 1


# ================================================================ hastaya özel kural (BR-17)
def test_patient_specific_rule_overrides_global_rule_of_same_kind(db):
    glob = add_rule(db, params={"operator": ">=", "value": 250})
    own = add_rule(db, params={"operator": ">=", "value": 200}, patient_id=PATIENT)
    add_reading(db, 220)
    add_reading(db, 260)
    assert alerts_for(db, glob) == []                    # genel kural hiç çalışmaz
    [a] = alerts_for(db, own)
    assert a["occurrence_count"] == 2


def test_patient_specific_threshold_does_not_disable_global_trend(db):
    trend = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"})
    add_rule(db, params={"operator": ">=", "value": 500}, patient_id=PATIENT)
    for v in (100, 105, 111):
        add_reading(db, v)
    assert len(alerts_for(db, trend)) == 1               # farklı kural türü etkilenmez


def test_patient_low_threshold_does_not_disable_global_high_threshold(db):
    # Proje 3: hastaya "düşük şeker" sınırı yazılınca sistemin "yüksek şeker" güvenlik eşiği çalışmaya devam eder
    high = add_rule(db, params={"operator": ">=", "value": 250})
    low = add_rule(db, params={"operator": "<=", "value": 70}, patient_id=PATIENT)
    add_reading(db, 260)
    add_reading(db, 60)
    assert len(alerts_for(db, high)) == 1
    assert len(alerts_for(db, low)) == 1


def test_patient_diastolic_rule_does_not_disable_global_systolic_rule(db):
    systolic = add_rule(db, reading_type="BP", params={"operator": ">=", "value": 160})
    add_rule(db, reading_type="BP", patient_id=PATIENT,
             params={"operator": ">=", "value": 95, "field": "diastolic"})
    add_reading(db, 170, reading_type="BP", unit="mmHg", secondary=80)
    assert len(alerts_for(db, systolic)) == 1            # farklı alan: genel kural çalışır


def test_patient_decreasing_trend_does_not_disable_global_increasing_trend(db):
    inc = add_rule(db, kind="TREND", params={"n": 3, "direction": "increasing"})
    add_rule(db, kind="TREND", params={"n": 3, "direction": "decreasing"}, patient_id=PATIENT)
    for v in (100, 105, 111):
        add_reading(db, v)
    assert len(alerts_for(db, inc)) == 1


def test_other_patients_rule_does_not_apply(db):
    other = make_patient(db)
    glob = add_rule(db, params={"operator": ">=", "value": 250})
    add_rule(db, params={"operator": ">=", "value": 100}, patient_id=other)
    add_reading(db, 260)                                  # PATIENT için
    assert len(alerts_for(db, glob)) == 1                 # başka hastanın kuralı genel kuralı kapatmaz


def test_unknown_reading_returns_empty(db):
    assert evaluate_reading(db, 987654321) == []


# ---------------------------------------------------------------- CR-12 kötüleşen uyarı
def _seen_count(db, alert_id):
    return db.execute(text("SELECT COUNT(*) FROM AlertSeen WHERE alert_id = :a"), {"a": alert_id}).scalar()


def _mark_seen(db, alert_id, *users):
    for u in users:
        db.execute(text("INSERT IGNORE INTO AlertSeen (alert_id, user_id) VALUES (:a, :u)"), {"a": alert_id, "u": u})


def test_worse_value_updates_message_and_marks_alert_new_again(db):
    rule = add_rule(db, params={"operator": ">=", "value": 250})
    first, _ = add_reading(db, 260)
    alert = alerts_for(db, rule)[0]
    _mark_seen(db, alert["alert_id"], 2, 3)          # doktor ve hasta gördü
    worse, _ = add_reading(db, 290)
    alert = alerts_for(db, rule)
    assert len(alert) == 1                             # BR-18: yine tek uyarı
    alert = alert[0]
    assert "290" in alert["message"] and "260" not in alert["message"]
    assert alert["triggering_reading_id"] == worse
    assert alert["occurrence_count"] == 2
    assert _seen_count(db, alert["alert_id"]) == 0      # herkes için yeniden "yeni"
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ALERT_WORSENED' "
                           "AND entity_id = :a"), {"a": alert["alert_id"]}).scalar() == 1
    # denetim kaydına ölçüm değeri yazılmaz
    details = db.execute(text("SELECT details FROM AuditLogs WHERE action_type = 'ALERT_WORSENED' "
                              "AND entity_id = :a"), {"a": alert["alert_id"]}).scalar()
    assert "290" not in details


def test_better_value_keeps_worst_message_and_seen_state(db):
    rule = add_rule(db, params={"operator": ">=", "value": 250})
    add_reading(db, 290)
    alert = alerts_for(db, rule)[0]
    _mark_seen(db, alert["alert_id"], 2)
    add_reading(db, 260)                                # hâlâ yüksek ama daha iyi
    alert = alerts_for(db, rule)[0]
    assert "290" in alert["message"]
    assert alert["occurrence_count"] == 2
    assert _seen_count(db, alert["alert_id"]) == 1


def test_low_threshold_worsens_when_value_drops(db):
    rule = add_rule(db, params={"operator": "<=", "value": 70}, patient_id=PATIENT)
    add_reading(db, 65)
    add_reading(db, 52)
    assert "52" in alerts_for(db, rule)[0]["message"]
    add_reading(db, 60)
    assert "52" in alerts_for(db, rule)[0]["message"]


def test_diastolic_rule_compares_diastolic_value(db):
    rule = add_rule(db, reading_type="BP", params={"operator": ">=", "value": 95, "field": "diastolic"})
    add_reading(db, 150, reading_type="BP", unit="mmHg", secondary=98)
    add_reading(db, 140, reading_type="BP", unit="mmHg", secondary=104)   # büyük düştü, küçük kötüleşti
    assert "140/104" in alerts_for(db, rule)[0]["message"]


def test_worsened_alert_under_review_stays_with_doctor(db):
    rule = add_rule(db, params={"operator": ">=", "value": 250})
    add_reading(db, 260)
    aid = alerts_for(db, rule)[0]["alert_id"]
    db.execute(text("UPDATE Alerts SET status = 'UNDER_REVIEW', reviewed_by_user_id = 2, "
                    "reviewed_at = UTC_TIMESTAMP(), acknowledged_by_user_id = 2, "
                    "acknowledged_at = UTC_TIMESTAMP() WHERE alert_id = :a"), {"a": aid})
    _mark_seen(db, aid, 2)
    add_reading(db, 310)
    alert = alerts_for(db, rule)[0]
    assert alert["status"] == "UNDER_REVIEW" and alert["reviewed_by_user_id"] == 2
    assert "310" in alert["message"]
    assert _seen_count(db, aid) == 0
