"""Proje 3 · CR-12: ölçüm iptal edilince onun oluşturduğu açık uyarı kapanır (READING_VOIDED).

Seed: patient 1 = hasta@demo.local (user 3), atanmış doktor = user 2.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1
DAY = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")


def _glucose(value, measured_at):
    return {"reading_type": "GLUCOSE", "value_primary": value, "unit": "mg/dL", "measured_at": measured_at}


def _post(client, headers, body):
    return client.post(f"/api/patients/{PATIENT}/readings", headers=headers, json=body)


def _patient_rule(db, value=250):
    # Hastaya özel eşik: seed'deki genel kuralların durumundan bağımsız test.
    rid = db.execute(text(
        """
        INSERT INTO AlertRules (patient_id, created_by_user_id, approved_by_user_id, name, reading_type,
            rule_kind, condition_params, severity, approval_status, source_reference, version, approved_at)
        VALUES (:pid, 2, 2, 'TEST-iptal-kurali', 'GLUCOSE', 'THRESHOLD',
            JSON_OBJECT('operator','>=','value',:v), 'WARNING', 'ACTIVE', 'test', 1, UTC_TIMESTAMP())
        """
    ), {"pid": PATIENT, "v": value}).lastrowid
    db.commit()
    return rid


def _alert_of(db, rule_id):
    return db.execute(text(
        "SELECT alert_id, status, resolution_action, reviewed_by_user_id FROM Alerts WHERE rule_id = :r"
    ), {"r": rule_id}).mappings().all()


def _void(client, headers, reading_id, reason="Yanlış yazdım"):
    return client.post(f"/api/readings/{reading_id}/void", headers=headers, json={"reason": reason})


def test_voiding_the_only_trigger_closes_alert(client, db, auth_header):
    rule = _patient_rule(db)
    h = auth_header(SEED_USERS["hasta"])
    r = _post(client, h, _glucose(260, measured_at=f"{DAY} 17:00:00"))
    assert len(r.json()["triggered_alerts"]) == 1
    v = _void(client, h, r.json()["reading_id"])
    assert v.status_code == 200, v.text
    assert v.json()["closed_alerts"] == 1
    (a,) = _alert_of(db, rule)
    assert (a["status"], a["resolution_action"], a["reviewed_by_user_id"]) == ("RESOLVED", "READING_VOIDED", 3)
    log = db.execute(text(
        "SELECT details FROM AuditLogs WHERE action_type = 'ALERT_RESOLVED' AND entity_id = :a"
    ), {"a": a["alert_id"]}).scalar()
    assert "READING_VOIDED" in log and "260" not in log      # BR-31: değer yazılmaz


def test_alert_stays_open_while_another_trigger_is_valid(client, db, auth_header):
    rule = _patient_rule(db)
    h = auth_header(SEED_USERS["hasta"])
    first = _post(client, h, _glucose(260, measured_at=f"{DAY} 18:00:00")).json()["reading_id"]
    second = _post(client, h, _glucose(300, measured_at=f"{DAY} 19:00:00")).json()["reading_id"]
    assert len(_alert_of(db, rule)) == 1                     # BR-18: tek uyarı, sayaç 2

    assert _void(client, h, first).json()["closed_alerts"] == 0
    assert _alert_of(db, rule)[0]["status"] != "RESOLVED"    # 300 hâlâ geçerli: uyarı gizlenmez

    assert _void(client, h, second).json()["closed_alerts"] == 1
    assert _alert_of(db, rule)[0]["resolution_action"] == "READING_VOIDED"


def test_voiding_unrelated_reading_closes_nothing(client, db, auth_header):
    rule = _patient_rule(db)
    h = auth_header(SEED_USERS["hasta"])
    _post(client, h, _glucose(270, measured_at=f"{DAY} 20:00:00"))
    normal = _post(client, h, _glucose(110, measured_at=f"{DAY} 20:30:00")).json()["reading_id"]
    assert _void(client, h, normal).json()["closed_alerts"] == 0
    assert _alert_of(db, rule)[0]["status"] != "RESOLVED"


def test_doctor_void_records_doctor_as_closer(client, db, auth_header):
    rule = _patient_rule(db)
    rid = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(280, measured_at=f"{DAY} 21:00:00")).json()["reading_id"]
    v = _void(client, auth_header(SEED_USERS["doktor"]), rid, "Cihaz hatası")
    assert v.json()["closed_alerts"] == 1
    assert _alert_of(db, rule)[0]["reviewed_by_user_id"] == 2
