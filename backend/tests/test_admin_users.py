"""DC-06: yönetici hesap onayı testleri."""
from sqlalchemy import text

from tests.conftest import SEED_USERS

NEW_DOCTOR = {
    "full_name": "Dr. Yeni Doktor",
    "email": "dr.onay@test.local",
    "password": "GuvenliSifre2026",
    "role": "DOKTOR",
    "kvkk_consent": True,
    "license_no": "TEST-ONAY-01",
    "specialty": "Geriatri",
}
NEW_PATIENT = {
    "full_name": "Onay Bekleyen Hasta",
    "email": "hasta.onay@test.local",
    "password": "GuvenliSifre2026",
    "role": "HASTA",
    "kvkk_consent": True,
    "birth_date": "1952-02-02",
    "height_cm": 158,
    "gender": "K",
}


def _register(client, body):
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()["user_id"]


def _login(client, body):
    return client.post("/api/auth/login", json={"email": body["email"], "password": body["password"]})


def test_pending_list_shows_new_accounts_with_doctor_license(client, auth_header):
    doc = _register(client, NEW_DOCTOR)
    pat = _register(client, NEW_PATIENT)
    r = client.get("/api/admin/pending-users", headers=auth_header(SEED_USERS["yonetici"]))
    assert r.status_code == 200
    by_id = {u["user_id"]: u for u in r.json()}
    assert by_id[doc]["requested_role"] == "DOKTOR"
    assert by_id[doc]["license_no"] == "TEST-ONAY-01"
    assert by_id[pat]["requested_role"] == "HASTA" and by_id[pat]["license_no"] is None
    # Aktif seed hesapları listede yok
    assert not {1, 2, 3, 4} & by_id.keys()


def test_pending_list_contains_no_health_data(client, auth_header):
    _register(client, NEW_PATIENT)
    r = client.get("/api/admin/pending-users", headers=auth_header(SEED_USERS["yonetici"]))
    keys = set(r.json()[0].keys())
    assert not keys & {"birth_date", "height_cm", "gender", "readings"}   # BR-27


def test_approve_activates_account_and_user_can_login(client, db, auth_header):
    uid = _register(client, NEW_PATIENT)
    assert _login(client, NEW_PATIENT).status_code == 403
    r = client.post(f"/api/admin/users/{uid}/approve", headers=auth_header(SEED_USERS["yonetici"]))
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert _login(client, NEW_PATIENT).status_code == 200
    logged = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='ACCOUNT_APPROVED' AND entity_id=:u AND user_id=1"),
        {"u": uid},
    ).scalar()
    assert logged == 1


def test_reject_keeps_account_inactive_and_hides_it(client, auth_header):
    uid = _register(client, NEW_DOCTOR)
    admin = auth_header(SEED_USERS["yonetici"])
    r = client.post(f"/api/admin/users/{uid}/reject", headers=admin, json={"reason": "ruhsat doğrulanamadı"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    ids = {u["user_id"] for u in client.get("/api/admin/pending-users", headers=admin).json()}
    assert uid not in ids
    login = _login(client, NEW_DOCTOR)
    assert login.status_code == 403 and "reddedildi" in login.json()["detail"]


def test_rejected_account_cannot_be_approved_or_rejected_again(client, auth_header):
    uid = _register(client, NEW_DOCTOR)
    admin = auth_header(SEED_USERS["yonetici"])
    client.post(f"/api/admin/users/{uid}/reject", headers=admin)
    assert client.post(f"/api/admin/users/{uid}/approve", headers=admin).status_code == 409
    assert client.post(f"/api/admin/users/{uid}/reject", headers=admin).status_code == 409


def test_already_active_account_returns_409(client, auth_header):
    admin = auth_header(SEED_USERS["yonetici"])
    assert client.post("/api/admin/users/3/approve", headers=admin).status_code == 409
    assert client.post("/api/admin/users/3/reject", headers=admin).status_code == 409


def test_unknown_user_returns_404(client, auth_header):
    r = client.post("/api/admin/users/999999/approve", headers=auth_header(SEED_USERS["yonetici"]))
    assert r.status_code == 404


def test_non_admin_roles_are_forbidden(client, db, auth_header):
    uid = _register(client, NEW_PATIENT)
    for role in ("doktor", "hasta", "bakici"):
        h = auth_header(SEED_USERS[role])
        assert client.get("/api/admin/pending-users", headers=h).status_code == 403
        assert client.post(f"/api/admin/users/{uid}/approve", headers=h).status_code == 403
    assert db.execute(text("SELECT is_active FROM Users WHERE user_id=:u"), {"u": uid}).scalar() == 0


def test_without_token_returns_401(client):
    assert client.get("/api/admin/pending-users").status_code == 401


def test_gender_accepts_only_k_or_e(client):
    assert client.post("/api/auth/register", json={**NEW_PATIENT, "gender": "KADIN"}).status_code == 422
    assert client.post("/api/auth/register", json={**NEW_PATIENT, "gender": "E"}).status_code == 201


def test_timestamps_are_stored_in_utc(db):
    # BR-05: bağlantı UTC'ye ayarlı olmalı
    assert db.execute(text("SELECT @@session.time_zone")).scalar() == "+00:00"
