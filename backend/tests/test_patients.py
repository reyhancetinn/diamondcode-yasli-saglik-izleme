"""DC-09/DC-10 yardımcı: erişilebilir hasta listesi testleri."""
from tests.conftest import SEED_USERS

UNASSIGNED_DOCTOR = (5, "DOKTOR")  # doktor2@demo.local


def _ids(client, header):
    r = client.get("/api/patients/accessible", headers=header)
    assert r.status_code == 200, r.text
    return {p["patient_id"] for p in r.json()}


def test_patient_sees_only_self(client, auth_header):
    assert _ids(client, auth_header(SEED_USERS["hasta"])) == {1}


def test_assigned_doctor_sees_assigned_patient(client, auth_header):
    assert 1 in _ids(client, auth_header(SEED_USERS["doktor"]))


def test_caregiver_sees_patient_with_view_permission(client, auth_header):
    assert 1 in _ids(client, auth_header(SEED_USERS["bakici"]))


def test_unassigned_doctor_sees_none(client, auth_header):
    assert _ids(client, auth_header(UNASSIGNED_DOCTOR)) == set()


def test_admin_sees_none(client, auth_header):
    # Yönetici sağlık verisine erişmez (BR-27)
    assert _ids(client, auth_header(SEED_USERS["yonetici"])) == set()


def test_requires_login(client):
    assert client.get("/api/patients/accessible").status_code == 401
