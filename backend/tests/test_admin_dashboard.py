"""B3: yönetici paneli testleri (FR-43, BR-27).

Seed durumu: aktif kullanıcılar -> YONETICI 1, DOKTOR 2, HASTA 1, BAKICI 1;
onay bekleyen -> 1 (bekleyen@demo.local, user 6).
"""
import json

import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

URL = "/api/admin/dashboard"
ADMIN = SEED_USERS["yonetici"]
EXPECTED_KEYS = {
    "users_by_role", "total_active_users", "pending_accounts",
    "failed_logins_24h", "recent_failed_logins", "backup",
}


def _dashboard(client, auth_header):
    r = client.get(URL, headers=auth_header(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()


def _wrong_login(client, email="hasta@demo.local"):
    return client.post("/api/auth/login", json={"email": email, "password": "yanlis-sifre"})


# ------------------------------------------------------------------ yetki
@pytest.mark.parametrize("role", ["hasta", "doktor", "bakici"])
def test_non_admin_roles_are_forbidden(client, auth_header, role):
    assert client.get(URL, headers=auth_header(SEED_USERS[role])).status_code == 403


def test_forbidden_attempt_is_audited(client, db, auth_header):
    client.get(URL, headers=auth_header(SEED_USERS["bakici"]))
    n = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='ACCESS_DENIED' AND user_id = 4 AND details LIKE '%/admin/dashboard%'")
    ).scalar()
    assert n == 1


def test_requires_login(client):
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers={"Authorization": "Bearer bozuk.token.degeri"}).status_code == 401


# ------------------------------------------------------------------ sayılar
def test_counts_match_seed(client, auth_header):
    d = _dashboard(client, auth_header)
    assert d["users_by_role"] == {"HASTA": 1, "DOKTOR": 2, "BAKICI": 1, "YONETICI": 1}
    assert d["total_active_users"] == 5
    assert d["pending_accounts"] == 1


def test_approving_pending_account_updates_counts(client, auth_header):
    client.post("/api/admin/users/6/approve", headers=auth_header(ADMIN))
    d = _dashboard(client, auth_header)
    assert d["pending_accounts"] == 0
    assert d["users_by_role"]["HASTA"] == 2 and d["total_active_users"] == 6


def test_rejected_account_is_not_pending_and_not_active(client, auth_header):
    client.post("/api/admin/users/6/reject", headers=auth_header(ADMIN), json={})
    d = _dashboard(client, auth_header)
    assert d["pending_accounts"] == 0
    assert d["users_by_role"]["HASTA"] == 1 and d["total_active_users"] == 5


def test_new_registration_counts_as_pending(client, auth_header):
    r = client.post(
        "/api/auth/register",
        json={
            "full_name": "Yeni Bakıcı", "email": "yeni.bakici.panel@test.local", "password": "GuvenliSifre2026",
            "role": "BAKICI", "kvkk_consent": True,
        },
    )
    assert r.status_code == 201, r.text
    d = _dashboard(client, auth_header)
    # CR-08: bakıcı (yakın) hesabı onay beklemez; hemen aktif sayılır
    assert d["pending_accounts"] == 1
    assert d["users_by_role"]["BAKICI"] == 2


# ------------------------------------------------------------------ başarısız girişler
def test_failed_login_is_counted_and_listed(client, auth_header):
    before = _dashboard(client, auth_header)["failed_logins_24h"]
    assert _wrong_login(client).status_code == 401
    d = _dashboard(client, auth_header)
    assert d["failed_logins_24h"] == before + 1
    latest = d["recent_failed_logins"][0]
    assert latest["email"] == "hasta@demo.local"
    assert latest["outcome"] == "FAILURE"
    assert latest["reason"].startswith("hatalı şifre")


def test_unknown_email_attempt_is_listed_without_account(client, auth_header):
    assert _wrong_login(client, "kimse@yok.local").status_code == 401
    latest = _dashboard(client, auth_header)["recent_failed_logins"][0]
    assert latest["email"] is None and latest["reason"] == "bilinmeyen e-posta"


def test_pending_account_login_is_listed_as_denied(client, auth_header):
    r = client.post("/api/auth/login", json={"email": "bekleyen@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 403
    latest = _dashboard(client, auth_header)["recent_failed_logins"][0]
    assert latest["email"] == "bekleyen@demo.local" and latest["outcome"] == "DENIED"


def test_successful_login_is_not_a_failed_login(client, auth_header):
    before = _dashboard(client, auth_header)["failed_logins_24h"]
    r = client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 200
    assert _dashboard(client, auth_header)["failed_logins_24h"] == before


def test_old_failures_are_not_in_24h_count_but_stay_in_recent_list(client, db, auth_header):
    before = _dashboard(client, auth_header)["failed_logins_24h"]
    db.execute(
        text(
            "INSERT INTO AuditLogs (user_id, action_type, outcome, details, occurred_at) "
            "VALUES (NULL, 'LOGIN', 'FAILURE', 'eski deneme', UTC_TIMESTAMP() - INTERVAL 3 DAY)"
        )
    )
    d = _dashboard(client, auth_header)
    assert d["failed_logins_24h"] == before
    assert any(x["reason"] == "eski deneme" for x in d["recent_failed_logins"])


def test_recent_list_is_limited_to_ten_newest_first(client, auth_header):
    for _ in range(12):
        _wrong_login(client, "kimse@yok.local")
    rows = _dashboard(client, auth_header)["recent_failed_logins"]
    assert len(rows) == 10
    assert [r["occurred_at"] for r in rows] == sorted((r["occurred_at"] for r in rows), reverse=True)


# ------------------------------------------------------------------ gizlilik (BR-27)
def test_response_has_only_agreed_fields_and_no_health_data(client, db, auth_header):
    # Sağlık verisi ve açık uyarı olsa bile panelde görünmez.
    db.execute(
        text(
            "INSERT INTO Alerts (patient_id, rule_id, rule_version, severity, status, message, "
            "window_start, window_end, last_occurrence_at) "
            "VALUES (1, 1, 1, 'WARNING', 'NEW', 'test', UTC_TIMESTAMP(), UTC_TIMESTAMP(), UTC_TIMESTAMP())"
        )
    )
    d = _dashboard(client, auth_header)
    assert set(d) == EXPECTED_KEYS
    flat = json.dumps(d, ensure_ascii=False).lower()
    for forbidden in ("alert", "uyarı sayısı", "reading", "glucose", "olcum", "ölçüm", "mg/dl", "lab", "ecg"):
        assert forbidden not in flat, forbidden


def test_backup_status_is_honest_and_does_not_invent_a_date(client, auth_header):
    backup = _dashboard(client, auth_header)["backup"]
    assert backup["status"] == "NOT_CONFIGURED" and backup["last_backup_at"] is None
    assert backup["note"]
