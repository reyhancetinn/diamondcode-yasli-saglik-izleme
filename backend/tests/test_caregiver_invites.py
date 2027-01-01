"""TC-165–167. Davet tablosu kurulmuş test veritabanında çalıştırılır."""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

CREATE = "/api/patients/me/invites"
ACCEPT = "/api/caregiver/invites/accept"
KEYS = ("can_view_readings", "can_enter_readings", "can_view_labs", "can_receive_alerts")


def test_create_invite(client, db, auth_header):
    patient = auth_header(SEED_USERS["hasta"])
    r = client.post(CREATE, headers=patient, json={})
    assert r.status_code == 201, r.text
    item = r.json()
    assert all(item[k] is False for k in KEYS)
    assert r.headers["cache-control"] == "no-store"
    assert "code" not in client.get(CREATE, headers=patient).json()[0]
    row = db.execute(text("""
        SELECT code, status, TIMESTAMPDIFF(SECOND, created_at, expires_at) AS seconds
        FROM CaregiverInvites WHERE invite_id=:i
    """), {"i": item["id"]}).mappings().one()
    assert row["seconds"] == 86400
    assert item["code"] == row["code"] and row["status"] == "ACTIVE"
    assert len(item["code"]) == 6 and item["code"].isdigit()
    assert client.post(CREATE, headers=patient, json={"can_view_ecg": True}).status_code == 422


def test_accept_invite(client, db, auth_header):
    patient = auth_header(SEED_USERS["hasta"])
    caregiver = auth_header(SEED_USERS["bakici"])
    code = client.post(CREATE, headers=patient, json={"can_view_labs": True}).json()["code"]
    body = {"code": code}
    assert client.post(ACCEPT, headers=caregiver, json={**body, "can_enter_readings": True}).status_code == 422
    assert client.post(ACCEPT, headers=caregiver, json=body).status_code == 409
    assert len(client.get(CREATE, headers=patient).json()) == 1
    assert client.post("/api/caregiverassignments/2/revoke", headers=patient).status_code == 200
    r = client.post(ACCEPT, headers=caregiver, json=body)
    assert r.status_code == 200, r.text
    assert client.post(ACCEPT, headers=caregiver, json=body).status_code == 404
    assert client.get(CREATE, headers=patient).json() == []
    assigned = client.get("/api/caregiver/patients", headers=caregiver).json()[0]
    assert [assigned[k] for k in KEYS] == [False, False, True, False]
    assert db.execute(text("SELECT used_by_user_id FROM CaregiverInvites WHERE patient_id=1 AND status='USED'")).scalar() == 4
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='INVITE_ACCEPTED'")).scalar() == 1


def test_cancel_expire(client, db, auth_header):
    patient = auth_header(SEED_USERS["hasta"])
    caregiver = auth_header(SEED_USERS["bakici"])
    db.execute(text("UPDATE Users SET is_active=1 WHERE user_id=6"))
    other = auth_header((6, "HASTA"))
    invite = client.post(CREATE, headers=patient, json={}).json()
    path = f"{CREATE}/{invite['id']}/cancel"
    assert client.get(CREATE, headers=other).json() == []
    assert client.post(path, headers=other).status_code == 404
    assert client.post(path, headers=patient).status_code == 200
    assert db.execute(text("SELECT status FROM CaregiverInvites WHERE invite_id=:i"), {"i": invite["id"]}).scalar() == "CANCELLED"
    assert client.post(ACCEPT, headers=caregiver, json={"code": invite["code"]}).status_code == 404
    expired = client.post(CREATE, headers=patient, json={}).json()
    db.execute(text("""
        UPDATE CaregiverInvites SET created_at=UTC_TIMESTAMP()-INTERVAL 25 HOUR,
        expires_at=UTC_TIMESTAMP()-INTERVAL 1 HOUR WHERE invite_id=:i
    """), {"i": expired["id"]})
    assert client.post(ACCEPT, headers=caregiver, json={"code": expired["code"]}).status_code == 404
    assert client.get(CREATE, headers=patient).json() == []


@pytest.mark.parametrize("role", ["yonetici", "doktor", "hasta", "bakici"])
def test_invite_roles(client, auth_header, role):
    headers = auth_header(SEED_USERS[role])
    if role != "hasta":
        assert client.get(CREATE, headers=headers).status_code == 403
        assert client.post(CREATE, headers=headers, json={}).status_code == 403
        assert client.post(CREATE + "/1/cancel", headers=headers).status_code == 403
    if role != "bakici":
        assert client.post(ACCEPT, headers=headers, json={"code": "000000"}).status_code == 403
    assert client.post(ACCEPT, json={"code": "000000"}).status_code == 401


def test_invite_collision(client, db, auth_header, monkeypatch):
    patient = auth_header(SEED_USERS["hasta"])
    caregiver = auth_header(SEED_USERS["bakici"])
    numbers = iter([12345, 12345, 98765])
    monkeypatch.setattr("app.api.caregivers.secrets.randbelow", lambda limit: next(numbers))
    first = client.post(CREATE, headers=patient, json={}).json()
    second = client.post(CREATE, headers=patient, json={}).json()
    assert (first["code"], second["code"]) == ("012345", "098765")
    db.execute(text("""
        INSERT INTO CaregiverInvites (patient_id, code, expires_at)
        VALUES (2, '012345', UTC_TIMESTAMP() + INTERVAL 1 HOUR)
    """))
    assert client.post(ACCEPT, headers=caregiver, json={"code": "012345"}).status_code == 404
    assert len(client.get(CREATE, headers=patient).json()) == 2


def test_invite_attempt_limit(client, auth_header):
    headers = auth_header(SEED_USERS["bakici"])
    for bad in ("12A456", "12345", "1234567"):
        assert client.post(ACCEPT, headers=headers, json={"code": bad}).status_code == 422
    for _ in range(5):
        assert client.post(ACCEPT, headers=headers, json={"code": "000000"}).status_code == 404
    assert client.post(ACCEPT, headers=headers, json={"code": "000000"}).status_code == 429
