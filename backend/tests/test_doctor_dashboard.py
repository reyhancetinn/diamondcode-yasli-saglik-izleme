"""Doktor paneli testleri (DC-15 · G2).

Kabul ölçütü: yalnızca atanmış hastalar listelenir.
"""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

DOCTOR2 = (5, "DOKTOR")  # seed: hiçbir hastaya atanmamış ikinci doktor


@pytest.fixture
def doctor(auth_header):
    return auth_header(SEED_USERS["doktor"])


def add_alert(db, status="NOTIFIED", severity="WARNING"):
    return db.execute(
        text(
            """
            INSERT INTO Alerts (patient_id, rule_id, rule_version, severity, status, message,
                                window_start, window_end, last_occurrence_at, notification_status, notified_at,
                                acknowledged_by_user_id, acknowledged_at, reviewed_by_user_id, reviewed_at)
            VALUES (1, 1, 1, :sev, :st, 'TEST uyarısı', UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP(),
                    'SENT', UTC_TIMESTAMP(),
                    IF(:st IN ('ACKNOWLEDGED','UNDER_REVIEW','RESOLVED'), 3, NULL),
                    IF(:st IN ('ACKNOWLEDGED','UNDER_REVIEW','RESOLVED'), UTC_TIMESTAMP(), NULL),
                    IF(:st IN ('UNDER_REVIEW','RESOLVED'), 2, NULL),
                    IF(:st IN ('UNDER_REVIEW','RESOLVED'), UTC_TIMESTAMP(), NULL))
            """
        ),
        {"st": status, "sev": severity},
    ).lastrowid


def test_doctor_sees_assigned_patient(client, doctor):
    r = client.get("/api/doctor/dashboard", headers=doctor)
    assert r.status_code == 200, r.text
    data = r.json()
    assert [p["patient_id"] for p in data["patients"]] == [1]
    p = data["patients"][0]
    assert p["full_name"] == "Demo Hasta" and p["age"] >= 0
    assert data["totals"]["patients"] == 1


def test_unassigned_doctor_sees_no_patients(client, auth_header):
    data = client.get("/api/doctor/dashboard", headers=auth_header(DOCTOR2)).json()
    assert data["patients"] == [] and data["totals"]["patients"] == 0


def test_ended_assignment_drops_patient(client, db, doctor):
    db.execute(text("UPDATE PatientAssignments SET status = 'ENDED', end_date = UTC_DATE() WHERE assignment_id = 1"))
    assert client.get("/api/doctor/dashboard", headers=doctor).json()["patients"] == []


@pytest.mark.parametrize("who", ["hasta", "bakici", "yonetici"])
def test_only_doctor_can_open_dashboard(client, db, auth_header, who):
    before = db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ACCESS_DENIED'")).scalar()
    assert client.get("/api/doctor/dashboard", headers=auth_header(SEED_USERS[who])).status_code == 403
    after = db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ACCESS_DENIED'")).scalar()
    assert after == before + 1


def test_unauthenticated_request_is_rejected(client):
    assert client.get("/api/doctor/dashboard").status_code == 401


def test_alert_counts(client, db, doctor):
    base = client.get("/api/doctor/dashboard", headers=doctor).json()["patients"][0]
    add_alert(db, "NOTIFIED", "URGENT")
    add_alert(db, "ACKNOWLEDGED", "WARNING")
    add_alert(db, "UNDER_REVIEW", "WARNING")
    add_alert(db, "RESOLVED", "URGENT")          # kapatılmış: sayılmaz

    data = client.get("/api/doctor/dashboard", headers=doctor).json()
    p = data["patients"][0]
    assert p["open_alerts"] == base["open_alerts"] + 3
    assert p["urgent_alerts"] == base["urgent_alerts"] + 1
    # Proje 3: ele alınmayı bekleyen = NOTIFIED + ACKNOWLEDGED (hasta "Gördüm" dese de doktoru bekler)
    assert p["awaiting_review"] == base["awaiting_review"] + 2
    assert data["totals"]["open_alerts"] == p["open_alerts"]
    assert data["totals"]["under_review"] >= 1


def test_last_reading_ignores_voided(client, db, doctor):
    def add(value, minutes_ago, status="ACTIVE"):
        db.execute(
            text("INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, unit, "
                 "measured_at, source, status, void_reason) VALUES (1, 3, 'GLUCOSE', :v, 'mg/dL', "
                 "UTC_TIMESTAMP() - INTERVAL :m MINUTE, 'MANUAL', :st, IF(:st = 'VOIDED', 'Yanlış giriş', NULL))"),
            {"v": value, "m": minutes_ago, "st": status},
        )

    add(111, 5)
    add(999, 1, "VOIDED")                         # daha yeni ama iptal edilmiş
    last = client.get("/api/doctor/dashboard", headers=doctor).json()["patients"][0]["last_reading"]
    assert last["reading_type"] == "GLUCOSE" and last["value_primary"] == 111


def test_active_rule_count(client, doctor):
    before = client.get("/api/doctor/dashboard", headers=doctor).json()["totals"]["active_rules"]
    rule_id = client.post("/api/rules", headers=doctor, json={
        "name": "TEST - Panel sayacı", "reading_type": "SPO2", "rule_kind": "THRESHOLD",
        "condition_params": {"operator": "<", "value": 90}, "severity": "URGENT"}).json()["rule_id"]
    client.post(f"/api/rules/{rule_id}/validate", headers=doctor, json={"source_reference": "Test"})
    client.post(f"/api/rules/{rule_id}/activate", headers=doctor)
    after = client.get("/api/doctor/dashboard", headers=doctor).json()["totals"]["active_rules"]
    assert after == before + 1
