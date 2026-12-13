"""Uyarı durumları testleri (DC-13).

Kapsanan müşteri kararları ve kabul ölçütleri:
- Sıra NOTIFIED -> ACKNOWLEDGED -> UNDER_REVIEW -> RESOLVED; aşama atlanamaz.
- "Gördüm": hasta, uyarı izni olan bakıcı, atanmış doktor.
- İnceleme / kapatma yalnızca atanmış doktor; bakıcı 403 alır. Kapatırken not zorunlu.
- Her geçişte kim / ne zaman kaydedilir (Alerts alanları + AuditLogs).
- Yönetici uyarı göremez (BR-27).
"""
import pytest
from sqlalchemy import text

from app.services.rule_engine import evaluate_reading
from tests.conftest import SEED_USERS

PATIENT = 1
DOCTOR2 = (5, "DOKTOR")  # seed: hiçbir hastaya atanmamış ikinci doktor


@pytest.fixture
def alert_id(db):
    """Hasta 1 için sistemin NOTIFIED yaptığı örnek bir uyarı (seed kural 1)."""
    return db.execute(
        text(
            """
            INSERT INTO Alerts (patient_id, rule_id, rule_version, severity, status, message,
                                window_start, window_end, last_occurrence_at, notification_status, notified_at)
            VALUES (1, 1, 1, 'WARNING', 'NOTIFIED', 'TEST uyarısı', UTC_TIMESTAMP(), UTC_TIMESTAMP(),
                    UTC_TIMESTAMP(), 'SENT', UTC_TIMESTAMP())
            """
        )
    ).lastrowid


@pytest.fixture
def h(auth_header):
    return {who: auth_header(SEED_USERS[who]) for who in SEED_USERS} | {"doktor2": auth_header(DOCTOR2)}


def post(client, headers, alert_id, action, **body):
    return client.post(f"/api/alerts/{alert_id}/{action}", headers=headers, json=body or None)


def audit_count(db, action, alert_id=None):
    sql = "SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"
    params = {"a": action}
    if alert_id is not None:
        sql += " AND entity_type = 'Alerts' AND entity_id = :id"
        params["id"] = alert_id
    return db.execute(text(sql), params).scalar()


# ================================================================ listeleme
@pytest.mark.parametrize("who", ["hasta", "bakici", "doktor"])
def test_related_users_see_the_alert(client, h, alert_id, who):
    r = client.get("/api/alerts", headers=h[who])
    assert r.status_code == 200, r.text
    alert = next(a for a in r.json() if a["alert_id"] == alert_id)
    assert alert["status"] == "NOTIFIED"
    assert alert["patient_name"] == "Demo Hasta"
    assert alert["can_acknowledge"] is True


def test_only_assigned_doctor_gets_review_buttons(client, h, alert_id):
    post(client, h["hasta"], alert_id, "acknowledge")
    for who, expected in (("doktor", True), ("bakici", False), ("hasta", False)):
        alert = next(a for a in client.get("/api/alerts", headers=h[who]).json() if a["alert_id"] == alert_id)
        assert alert["can_review"] is expected, who


def test_unassigned_doctor_does_not_see_alert(client, h, alert_id):
    ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["doktor2"]).json()]
    assert alert_id not in ids


def test_caregiver_without_alert_permission_does_not_see_alert(client, db, h, alert_id):
    db.execute(text("UPDATE PatientAssignments SET can_receive_alerts = 0 WHERE assignment_id = 2"))
    ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["bakici"]).json()]
    assert alert_id not in ids
    assert post(client, h["bakici"], alert_id, "acknowledge").status_code == 403


def test_admin_cannot_see_alerts(client, db, h, alert_id):
    before = audit_count(db, "ACCESS_DENIED")
    assert client.get("/api/alerts", headers=h["yonetici"]).status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 1


def test_unauthenticated_request_is_rejected(client):
    assert client.get("/api/alerts").status_code == 401


def test_resolved_alerts_hidden_by_default(client, h, alert_id):
    post(client, h["doktor"], alert_id, "acknowledge")
    post(client, h["doktor"], alert_id, "review")
    post(client, h["doktor"], alert_id, "resolve", review_note="Hasta arandı, değer kontrol edildi.")
    open_ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["doktor"]).json()]
    all_ids = [a["alert_id"] for a in client.get("/api/alerts", params={"only_open": False},
                                                   headers=h["doktor"]).json()]
    assert alert_id not in open_ids and alert_id in all_ids


def test_list_rejects_unknown_status(client, h):
    assert client.get("/api/alerts", params={"status": "SILINDI"}, headers=h["doktor"]).status_code == 422


# ================================================================ durum akışı
def test_full_flow_records_who_and_when(client, db, h, alert_id):
    r = post(client, h["bakici"], alert_id, "acknowledge")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ACKNOWLEDGED"
    assert r.json()["acknowledged_by_name"] == "Demo Bakıcı"
    assert r.json()["acknowledged_at"] is not None

    r = post(client, h["doktor"], alert_id, "review")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "UNDER_REVIEW"
    assert r.json()["reviewed_by_user_id"] == SEED_USERS["doktor"][0]

    r = post(client, h["doktor"], alert_id, "resolve", review_note="Hasta arandı, değer kontrol edildi.")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "RESOLVED"
    assert r.json()["review_note"] == "Hasta arandı, değer kontrol edildi."
    assert r.json()["reviewed_at"] is not None

    for action in ("ALERT_ACKNOWLEDGED", "ALERT_REVIEW_STARTED", "ALERT_RESOLVED"):
        assert audit_count(db, action, alert_id) == 1, action
    # Denetim kaydına sağlık verisi / not yazılmaz
    details = db.execute(text("SELECT details FROM AuditLogs WHERE entity_type = 'Alerts' AND entity_id = :id"),
                         {"id": alert_id}).scalars().all()
    assert all("Hasta arandı" not in (d or "") for d in details)


@pytest.mark.parametrize("who", ["hasta", "bakici", "doktor"])
def test_who_can_acknowledge(client, h, alert_id, who):
    assert post(client, h[who], alert_id, "acknowledge").status_code == 200


def test_notified_cannot_jump_to_resolved(client, h, alert_id):
    r = post(client, h["doktor"], alert_id, "resolve", review_note="Atlamaya çalışıyorum")
    assert r.status_code == 409
    assert post(client, h["doktor"], alert_id, "review").status_code == 409


def test_new_alert_cannot_be_acknowledged(client, db, h, alert_id):
    """NEW -> ACKNOWLEDGED de aşama atlamaktır; NOTIFIED durumunu sistem verir."""
    db.execute(text("UPDATE Alerts SET status = 'NEW' WHERE alert_id = :id"), {"id": alert_id})
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 409


def test_cannot_acknowledge_twice(client, h, alert_id):
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 200
    assert post(client, h["bakici"], alert_id, "acknowledge").status_code == 409


@pytest.mark.parametrize("who", ["hasta", "bakici", "yonetici"])
def test_only_doctor_can_review_and_resolve(client, h, alert_id, who):
    post(client, h["doktor"], alert_id, "acknowledge")
    assert post(client, h[who], alert_id, "review").status_code == 403
    post(client, h["doktor"], alert_id, "review")
    assert post(client, h[who], alert_id, "resolve", review_note="Kapatmaya çalışıyorum").status_code == 403


def test_unassigned_doctor_cannot_touch_alert(client, db, h, alert_id):
    before = audit_count(db, "ACCESS_DENIED")
    assert post(client, h["doktor2"], alert_id, "acknowledge").status_code == 403
    post(client, h["doktor"], alert_id, "acknowledge")
    assert post(client, h["doktor2"], alert_id, "review").status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 2


@pytest.mark.parametrize("body", [None, {}, {"review_note": ""}, {"review_note": "  "}, {"review_note": "x" * 2001}])
def test_resolve_requires_note(client, h, alert_id, body):
    post(client, h["doktor"], alert_id, "acknowledge")
    post(client, h["doktor"], alert_id, "review")
    r = client.post(f"/api/alerts/{alert_id}/resolve", headers=h["doktor"], json=body)
    assert r.status_code == 422


def test_unknown_alert_is_404(client, h):
    assert post(client, h["doktor"], 999999, "acknowledge").status_code == 404


# ================================================================ kural motoruyla birlikte
def test_demo_flow_from_reading_to_resolved(client, db, h):
    """Demo: doktor kuralı aktifleştirir -> 260 girilir -> uyarı -> görüldü -> incelendi -> kapandı."""
    source = {"source_reference": "TEST KURALI - klinik değildir"}
    client.post("/api/rules/1/validate", json=source, headers=h["doktor"])
    client.post("/api/rules/1/activate", headers=h["doktor"])

    reading_id = db.execute(
        text("INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, unit, "
             "measured_at, source) VALUES (1, 3, 'GLUCOSE', 260, 'mg/dL', UTC_TIMESTAMP(), 'MANUAL')")
    ).lastrowid
    [new_alert] = evaluate_reading(db, reading_id)

    alert = next(a for a in client.get("/api/alerts", headers=h["bakici"]).json() if a["alert_id"] == new_alert)
    assert alert["status"] == "NOTIFIED" and alert["severity"] == "WARNING"

    assert post(client, h["bakici"], new_alert, "acknowledge").status_code == 200
    assert post(client, h["doktor"], new_alert, "review").status_code == 200
    r = post(client, h["doktor"], new_alert, "resolve", review_note="Hasta arandı, diyet hatırlatıldı.")
    assert r.json()["status"] == "RESOLVED"
