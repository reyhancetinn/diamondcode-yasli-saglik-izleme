"""Doktor seçimi / takip talebi testleri (Proje 3: CR-05, CR-06; TC-172 – TC-178)."""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1
DOCTOR, DOCTOR2 = 2, 5     # seed: Dahiliye (hastaya atanmış), Kardiyoloji (atanmamış)


@pytest.fixture
def hasta(auth_header):
    return auth_header(SEED_USERS["hasta"])


@pytest.fixture
def doktor(auth_header):
    return auth_header(SEED_USERS["doktor"])


@pytest.fixture
def doktor2(auth_header):
    return auth_header((DOCTOR2, "DOKTOR"))


def send(client, h, doctor_user_id=DOCTOR2, note="Tansiyonum için takip istiyorum"):
    return client.post("/api/doctor-requests", headers=h, json={"doctor_user_id": doctor_user_id, "note": note})


def audit(db, action):
    return db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"), {"a": action}).scalar()


def active_doctors(db):
    return [r[0] for r in db.execute(text(
        "SELECT assignee_user_id FROM PatientAssignments WHERE patient_id = 1 "
        "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'")).all()]


# ---------------------------------------------------------------- seçenekler ve takip alanı (CR-06)
def test_options_show_current_doctor_and_all_doctors(client, hasta):
    o = client.get("/api/doctor-requests/options", headers=hasta).json()
    assert o["current_doctor"]["doctor_user_id"] == DOCTOR and o["current_doctor"]["specialty"] == "Dahiliye"
    assert o["follow_up_area"] is None and o["pending_request"] is None
    assert {d["doctor_user_id"] for d in o["doctors"]} == {DOCTOR, DOCTOR2}   # alan seçilmemiş: hepsi
    assert [a["code"] for a in o["areas"]] == ["DIYABET", "HIPERTANSIYON", "KALP", "GENEL"]


def test_area_filters_doctors_by_specialty(client, db, hasta):
    assert client.put("/api/doctor-requests/area", headers=hasta, json={"follow_up_area": "KALP"}).status_code == 204
    o = client.get("/api/doctor-requests/options", headers=hasta).json()
    assert o["follow_up_area"] == "KALP"
    assert [d["doctor_user_id"] for d in o["doctors"]] == [DOCTOR2]            # yalnızca kardiyoloji
    everyone = client.get("/api/doctor-requests/options", params={"tumu": True}, headers=hasta).json()["doctors"]
    assert {(d["doctor_user_id"], d["matches_area"]) for d in everyone} == {(DOCTOR, False), (DOCTOR2, True)}
    diyabet = client.get("/api/doctor-requests/options", params={"area": "DIYABET"}, headers=hasta).json()
    assert [d["doctor_user_id"] for d in diyabet["doctors"]] == [DOCTOR]      # dahiliye
    assert audit(db, "FOLLOW_UP_AREA_SET") == 1


def test_inactive_doctor_is_not_listed(client, db, hasta):
    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = :id"), {"id": DOCTOR2})
    ids = [d["doctor_user_id"] for d in client.get("/api/doctor-requests/options", headers=hasta).json()["doctors"]]
    assert DOCTOR2 not in ids
    assert send(client, hasta).status_code == 422


def test_invalid_area_is_rejected(client, hasta):
    assert client.put("/api/doctor-requests/area", headers=hasta, json={"follow_up_area": "KANSER"}).status_code == 422


# ---------------------------------------------------------------- talep (CR-05)
def test_patient_sends_request_and_doctor_sees_it(client, db, hasta, doktor2):
    client.put("/api/doctor-requests/area", headers=hasta, json={"follow_up_area": "HIPERTANSIYON"})
    r = send(client, hasta)
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "PENDING" and req["follow_up_area_label"] == "Hipertansiyon"
    inbox = client.get("/api/doctor-requests", params={"status": "PENDING"}, headers=doktor2).json()
    assert [x["request_id"] for x in inbox] == [req["request_id"]]
    assert inbox[0]["patient_name"] == "Demo Hasta" and inbox[0]["patient_note"] == "Tansiyonum için takip istiyorum"
    # Kabul edilmeden doktor hastanın verisini göremez
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doktor2).status_code == 403
    assert audit(db, "DOCTOR_REQUEST_CREATED") == 1


def test_only_one_pending_request(client, hasta):
    assert send(client, hasta).status_code == 201
    assert send(client, hasta).status_code == 409


def test_request_to_current_doctor_is_rejected(client, hasta):
    assert send(client, hasta, doctor_user_id=DOCTOR).status_code == 409


@pytest.mark.parametrize("target", [1, 3, 4, 999999])   # yönetici, hasta, bakıcı, olmayan
def test_request_target_must_be_doctor(client, hasta, target):
    assert send(client, hasta, doctor_user_id=target).status_code == 422


@pytest.mark.parametrize("who", ["doktor", "bakici", "yonetici"])
def test_only_patient_can_send(client, auth_header, who):
    assert send(client, auth_header(SEED_USERS[who])).status_code == 403


def test_cancel_then_send_again(client, db, hasta):
    rid = send(client, hasta).json()["request_id"]
    assert client.post(f"/api/doctor-requests/{rid}/cancel", headers=hasta).json()["status"] == "CANCELLED"
    assert client.post(f"/api/doctor-requests/{rid}/cancel", headers=hasta).status_code == 409
    assert send(client, hasta).status_code == 201
    assert audit(db, "DOCTOR_REQUEST_CANCELLED") == 1


# ---------------------------------------------------------------- doktorun yanıtı
def test_accept_makes_single_responsible_doctor(client, db, hasta, doktor, doktor2):
    rid = send(client, hasta).json()["request_id"]
    r = client.post(f"/api/doctor-requests/{rid}/accept", headers=doktor2)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ACCEPTED"
    assert active_doctors(db) == [DOCTOR2]                          # tek sorumlu doktor
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doktor2).status_code == 200
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doktor).status_code == 403   # eski doktor
    o = client.get("/api/doctor-requests/options", headers=hasta).json()
    assert o["current_doctor"]["doctor_user_id"] == DOCTOR2 and o["pending_request"] is None
    assert o["last_answer"]["status"] == "ACCEPTED"
    assert audit(db, "DOCTOR_REQUEST_ACCEPTED") == 1 and audit(db, "ASSIGNMENT_ENDED") == 1


def test_reject_needs_reason_and_keeps_current_doctor(client, db, hasta, doktor2):
    rid = send(client, hasta).json()["request_id"]
    assert client.post(f"/api/doctor-requests/{rid}/reject", headers=doktor2, json={"reason": ""}).status_code == 422
    r = client.post(f"/api/doctor-requests/{rid}/reject", headers=doktor2,
                    json={"reason": "Kontenjanım dolu, Dahiliye'den takip önerilir."})
    assert r.json()["status"] == "REJECTED"
    assert active_doctors(db) == [DOCTOR]
    last = client.get("/api/doctor-requests/options", headers=hasta).json()["last_answer"]
    assert last["response_note"].startswith("Kontenjanım dolu")
    assert client.post(f"/api/doctor-requests/{rid}/accept", headers=doktor2).status_code == 409


def test_other_doctor_cannot_answer(client, db, hasta, doktor):
    rid = send(client, hasta).json()["request_id"]
    before = audit(db, "ACCESS_DENIED")
    assert client.post(f"/api/doctor-requests/{rid}/accept", headers=doktor).status_code == 404
    assert audit(db, "ACCESS_DENIED") == before + 1
    assert client.get("/api/doctor-requests", headers=doktor).json() == []


def test_patient_cannot_accept_own_request(client, hasta):
    rid = send(client, hasta).json()["request_id"]
    assert client.post(f"/api/doctor-requests/{rid}/accept", headers=hasta).status_code == 403


def test_admin_assignment_also_keeps_single_doctor(client, db, auth_header):
    admin = auth_header(SEED_USERS["yonetici"])
    r = client.post("/api/admin/assignments", headers=admin, json={"patient_id": PATIENT, "doctor_user_id": DOCTOR2})
    assert r.status_code == 201, r.text
    assert active_doctors(db) == [DOCTOR2]


def test_list_forbidden_for_caregiver_and_admin(client, auth_header):
    for who in ("bakici", "yonetici"):
        assert client.get("/api/doctor-requests", headers=auth_header(SEED_USERS[who])).status_code == 403


# ================================================================ sahipsiz uyarı (ataması biten doktor)
def _under_review_alert(db, doctor_user_id=DOCTOR):
    alert_id = db.execute(text(
        "INSERT INTO Alerts (patient_id, rule_id, triggering_reading_id, rule_version, severity, status, message, "
        "window_start, window_end, last_occurrence_at, reviewed_by_user_id, reviewed_at) "
        "VALUES (1, 1, 2, 1, 'WARNING', 'UNDER_REVIEW', 'TEST', UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP(), "
        ":uid, UTC_TIMESTAMP())"), {"uid": doctor_user_id}).lastrowid
    return alert_id


def _alert(db, alert_id):
    return db.execute(text("SELECT status, reviewed_by_user_id, reviewed_at FROM Alerts WHERE alert_id = :id"),
                      {"id": alert_id}).mappings().one()


def test_doctor_change_releases_alerts_taken_by_old_doctor(client, db, hasta, doktor2):
    """Hasta doktor değiştirince eski doktorun 'ele aldığı' uyarı yeni doktorda 'ele alınmayı bekleyen' olur."""
    alert_id = _under_review_alert(db)
    rid = send(client, hasta).json()["request_id"]
    assert client.post(f"/api/doctor-requests/{rid}/accept", headers=doktor2).status_code == 200
    a = _alert(db, alert_id)
    assert a["status"] == "ACKNOWLEDGED" and a["reviewed_by_user_id"] is None and a["reviewed_at"] is None
    assert audit(db, "ALERT_REVIEW_RELEASED") == 1
    # Yeni doktor uyarıyı görür ve ele alabilir
    assert client.post(f"/api/alerts/{alert_id}/take", headers=doktor2).status_code == 200


def test_admin_ending_assignment_releases_alerts(client, db, auth_header):
    admin = auth_header(SEED_USERS["yonetici"])
    alert_id = _under_review_alert(db)
    assignment_id = db.execute(text(
        "SELECT assignment_id FROM PatientAssignments WHERE patient_id = 1 AND assignee_user_id = :uid "
        "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"), {"uid": DOCTOR}).scalar()
    r = client.post(f"/api/admin/assignments/{assignment_id}/end", headers=admin)
    assert r.status_code == 200, r.text
    assert _alert(db, alert_id)["status"] == "ACKNOWLEDGED"


def test_release_leaves_other_alerts_untouched(client, db, hasta, doktor2):
    """Başka doktorun ele aldığı, kapanmış ya da henüz ele alınmamış uyarılara dokunulmaz."""
    other = _under_review_alert(db, doctor_user_id=DOCTOR2)
    waiting = db.execute(text(
        "INSERT INTO Alerts (patient_id, rule_id, triggering_reading_id, rule_version, severity, status, message, "
        "window_start, window_end, last_occurrence_at) VALUES (1, 2, 2, 1, 'INFO', 'NOTIFIED', 'TEST', "
        "UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())")).lastrowid
    rid = send(client, hasta).json()["request_id"]
    client.post(f"/api/doctor-requests/{rid}/accept", headers=doktor2)
    assert _alert(db, other)["status"] == "UNDER_REVIEW" and _alert(db, other)["reviewed_by_user_id"] == DOCTOR2
    assert _alert(db, waiting)["status"] == "NOTIFIED"
    assert audit(db, "ALERT_REVIEW_RELEASED") == 0
