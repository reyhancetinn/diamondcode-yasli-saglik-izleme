"""Doktor ataması testleri (DC-14).

Kabul ölçütleri:
- Yönetici dışındaki roller atama yapamaz / sonlandıramaz (403).
- Atama sonlanınca doktor hastanın verisini göremez.
- Atama işlemleri AuditLogs'a yazılır.
"""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1
PENDING_PATIENT = 2           # seed: hesabı onay bekleyen hasta
DOCTOR, DOCTOR2 = 2, 5        # seed: doktor (hasta 1'e atanmış) ve atanmamış ikinci doktor
SEED_ASSIGNMENT = 1           # seed: hasta 1 <- doktor 2


@pytest.fixture
def admin(auth_header):
    return auth_header(SEED_USERS["yonetici"])


@pytest.fixture
def doctor2(auth_header):
    return auth_header((DOCTOR2, "DOKTOR"))


def assign(client, headers, patient_id=PATIENT, doctor_user_id=DOCTOR2):
    return client.post("/api/admin/assignments", headers=headers,
                       json={"patient_id": patient_id, "doctor_user_id": doctor_user_id})


def audit_count(db, action):
    return db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"), {"a": action}).scalar()


# ================================================================ atama
def test_admin_assigns_doctor(client, db, admin):
    r = assign(client, admin)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["status"] == "ACTIVE" and a["end_date"] is None
    assert a["patient_name"] == "Demo Hasta" and a["doctor_user_id"] == DOCTOR2
    assert a["granted_by_name"] == "Sistem Yöneticisi"
    assert audit_count(db, "ASSIGNMENT_CREATED") == 1


def test_newly_assigned_doctor_can_see_patient_data(client, admin, doctor2):
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doctor2).status_code == 403
    assign(client, admin)
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doctor2).status_code == 200


@pytest.mark.parametrize("who", ["doktor", "hasta", "bakici"])
def test_only_admin_can_assign(client, db, auth_header, who):
    before = audit_count(db, "ACCESS_DENIED")
    assert assign(client, auth_header(SEED_USERS[who])).status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 1


@pytest.mark.parametrize("who", ["doktor", "hasta", "bakici"])
def test_only_admin_can_end_or_list(client, auth_header, who):
    h = auth_header(SEED_USERS[who])
    assert client.post(f"/api/admin/assignments/{SEED_ASSIGNMENT}/end", headers=h).status_code == 403
    assert client.get("/api/admin/assignments", headers=h).status_code == 403
    assert client.get("/api/admin/assignments/options", headers=h).status_code == 403


def test_duplicate_active_assignment_is_rejected(client, admin):
    assert assign(client, admin, doctor_user_id=DOCTOR).status_code == 409


@pytest.mark.parametrize(
    "patient_id, doctor_user_id, code",
    [
        (999999, DOCTOR2, 404),          # hasta yok
        (PATIENT, 3, 422),               # kullanıcı doktor değil (hasta)
        (PATIENT, 999999, 422),          # kullanıcı yok
        (PENDING_PATIENT, DOCTOR2, 409), # hasta hesabı onaylanmamış
    ],
)
def test_invalid_assignment_is_rejected(client, admin, patient_id, doctor_user_id, code):
    assert assign(client, admin, patient_id, doctor_user_id).status_code == code


@pytest.mark.parametrize("body", [{}, {"patient_id": 1}, {"patient_id": "bir", "doctor_user_id": 5},
                                  {"patient_id": 0, "doctor_user_id": 5}])
def test_malformed_body_is_rejected(client, admin, body):
    assert client.post("/api/admin/assignments", headers=admin, json=body).status_code == 422


def test_inactive_doctor_cannot_be_assigned(client, db, admin):
    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = :id"), {"id": DOCTOR2})
    assert assign(client, admin).status_code == 409


# ================================================================ sonlandırma
def test_end_assignment_removes_doctor_access(client, db, admin, auth_header):
    doctor = auth_header(SEED_USERS["doktor"])
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doctor).status_code == 200

    r = client.post(f"/api/admin/assignments/{SEED_ASSIGNMENT}/end", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ENDED" and r.json()["end_date"] is not None
    assert audit_count(db, "ASSIGNMENT_ENDED") == 1

    # Atama sonlanınca doktor hastanın verisini göremez
    assert client.get(f"/api/patients/{PATIENT}/readings", headers=doctor).status_code == 403
    assert client.get(f"/api/patients/{PATIENT}/labs", headers=doctor).status_code == 403
    assert all(a["patient_id"] != PATIENT for a in client.get("/api/alerts", headers=doctor).json())


def test_end_twice_is_rejected(client, admin):
    assert client.post(f"/api/admin/assignments/{SEED_ASSIGNMENT}/end", headers=admin).status_code == 200
    assert client.post(f"/api/admin/assignments/{SEED_ASSIGNMENT}/end", headers=admin).status_code == 409


def test_caregiver_assignment_cannot_be_ended_here(client, admin):
    # assignment 2 bakıcı iznidir; onu hasta yönetir (DC-16)
    assert client.post("/api/admin/assignments/2/end", headers=admin).status_code == 404


def test_reassign_same_day_after_end(client, admin):
    first = assign(client, admin).json()
    client.post(f"/api/admin/assignments/{first['assignment_id']}/end", headers=admin)
    again = assign(client, admin)
    assert again.status_code == 201, again.text
    assert again.json()["status"] == "ACTIVE"


# ================================================================ listeleme
def test_list_and_options(client, admin):
    rows = client.get("/api/admin/assignments", headers=admin).json()
    assert [r["assignment_id"] for r in rows] == [SEED_ASSIGNMENT]

    client.post(f"/api/admin/assignments/{SEED_ASSIGNMENT}/end", headers=admin)
    assert client.get("/api/admin/assignments", headers=admin).json() == []
    ended = client.get("/api/admin/assignments", params={"only_active": False}, headers=admin).json()
    assert ended[0]["status"] == "ENDED"

    opts = client.get("/api/admin/assignments/options", headers=admin).json()
    assert {p["patient_id"] for p in opts["patients"]} == {PATIENT}          # onay bekleyen yok
    assert {d["doctor_user_id"] for d in opts["doctors"]} == {DOCTOR, DOCTOR2}
