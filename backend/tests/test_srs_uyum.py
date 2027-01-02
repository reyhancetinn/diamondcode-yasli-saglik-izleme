"""SRS uyum düzeltmeleri (Aralık 2026 son kontrol).

Kapsam: BR-26 ölçüm ekleme yetkisi, bakıcı izinleri, iptal gerekçesi, BR-06 geriye dönük
giriş, FR-21 BMI, FR-22/23 fark ve hız, FR-45 dönem seçimi, FR-33 sistem geçişi kaydı,
FR-53 salt-ekleme denetim kaydı, FR-04 şifre kuralı ve sıfırlama, FR-05 rol bazlı
oturum süresi, FR-08/09 profil, NFR-03 şifreleme, FR-27 kural sürümleme, FR-38/39 laboratuvar.
"""
import itertools
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.readings import bmi_value, compare
from app.core.config import settings
from app.core.crypto import decrypt_text, encrypt_text
from app.core.security import JWT_ALGORITHM, create_access_token, decode_access_token, hash_password
from tests.conftest import SEED_USERS

PATIENT = 1
_seq = itertools.count(1)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def new_patient(db, height=170):
    """Ölçümü olmayan, temiz bir hasta: (patient_id, auth başlığı)."""
    uid = db.execute(
        text("INSERT INTO Users (role_id, email, password_hash, full_name, is_active) "
             "SELECT role_id, :e, :h, 'Test Hasta', 1 FROM Roles WHERE role_name = 'HASTA'"),
        {"e": f"srs{next(_seq)}@test.local", "h": hash_password("GuvenliSifre2026")},
    ).lastrowid
    pid = db.execute(
        text("INSERT INTO Patients (user_id, birth_date, height_cm, kvkk_consent_at) "
             "VALUES (:u, '1950-01-01', :h, UTC_TIMESTAMP())"),
        {"u": uid, "h": height},
    ).lastrowid
    return pid, {"Authorization": f"Bearer {create_access_token(uid, 'HASTA')}"}, uid


def post_reading(client, headers, pid, rtype, value, when, unit=None, **extra):
    units = {"GLUCOSE": "mg/dL", "WEIGHT": "kg", "HEART_RATE": "bpm"}
    body = {"reading_type": rtype, "value_primary": value, "unit": unit or units[rtype],
            "measured_at": _ts(when), **extra}
    return client.post(f"/api/patients/{pid}/readings", headers=headers, json=body)


# ================================================================ BR-26 / FR-13 / FR-42
def test_accessible_patients_include_permission_flags(client, auth_header):
    [p] = client.get("/api/patients/accessible", headers=auth_header(SEED_USERS["doktor"])).json()
    assert p["can_view_readings"] and p["can_void"] and p["can_view_labs"]
    assert p["can_enter_readings"] is False          # doktor ölçüm girmez


def test_caregiver_with_only_enter_permission_sees_patient(client, db, auth_header):
    db.execute(text("UPDATE PatientAssignments SET can_view_readings=0, can_view_labs=0, can_enter_readings=1 "
                    "WHERE patient_id=1 AND assignee_user_id=4 AND assignment_type='CAREGIVER'"))
    r = client.get("/api/patients/accessible", headers=auth_header(SEED_USERS["bakici"]))
    [p] = r.json()
    assert p["patient_id"] == PATIENT
    assert p["can_enter_readings"] is True and p["can_view_readings"] is False and p["can_void"] is False


def test_blank_void_reason_is_rejected(client, auth_header):
    h = auth_header(SEED_USERS["hasta"])
    rid = post_reading(client, h, PATIENT, "GLUCOSE", 111, _now() - timedelta(hours=3)).json()["reading_id"]
    r = client.post(f"/api/readings/{rid}/void", headers=h, json={"reason": "    "})
    assert r.status_code == 422


# ================================================================ BR-06 / FR-16
def test_reading_older_than_7_days_needs_confirmation(client, auth_header):
    h = auth_header(SEED_USERS["hasta"])
    when = _now() - timedelta(days=8)
    r = post_reading(client, h, PATIENT, "GLUCOSE", 112, when)
    assert r.status_code == 422 and "7 günden eski" in r.json()["detail"]
    r = post_reading(client, h, PATIENT, "GLUCOSE", 112, when, confirm_old_date=True)
    assert r.status_code == 201


def test_reading_older_than_30_days_is_rejected(client, auth_header):
    r = post_reading(client, auth_header(SEED_USERS["hasta"]), PATIENT, "GLUCOSE", 113,
                     _now() - timedelta(days=31), confirm_old_date=True)
    assert r.status_code == 422 and "30 günden eski" in r.json()["detail"]


# ================================================================ FR-21 / FR-22 / FR-23 / FR-45
def test_bmi_formula_matches_srs_example():
    assert bmi_value(70.0, 170) == 24.2            # FR-21 kabul ölçütü
    assert bmi_value(70.0, None) is None


def test_compare_matches_srs_examples():
    t = datetime(2026, 12, 1, 8, 0)
    r = compare({"value_primary": 100, "measured_at": t}, {"value_primary": 110, "measured_at": t + timedelta(hours=1)})
    assert r["diff"] == 10 and r["diff_pct"] == 10.0              # FR-22
    r = compare({"value_primary": 100, "measured_at": t}, {"value_primary": 130, "measured_at": t + timedelta(hours=2)})
    assert r["rate_per_hour"] == 15                                  # FR-23


def test_weight_reading_returns_bmi(client, db):
    pid, h, _ = new_patient(db, height=170)
    r = post_reading(client, h, pid, "WEIGHT", 70.0, _now() - timedelta(hours=1))
    assert r.status_code == 201 and r.json()["bmi"] == 24.2


def test_history_has_diff_rate_and_skips_voided(client, db):
    pid, h, _ = new_patient(db)
    base = _now() - timedelta(hours=10)
    post_reading(client, h, pid, "GLUCOSE", 100, base)
    bad = post_reading(client, h, pid, "GLUCOSE", 400, base + timedelta(hours=1)).json()["reading_id"]
    client.post(f"/api/readings/{bad}/void", headers=h, json={"reason": "yanlış girildi"})
    post_reading(client, h, pid, "GLUCOSE", 130, base + timedelta(hours=2))

    rows = client.get(f"/api/patients/{pid}/readings?days=7", headers=h).json()
    latest = rows[0]
    assert latest["value_primary"] == 130
    assert latest["diff"] == 30 and latest["diff_pct"] == 30.0 and latest["rate_per_hour"] == 15
    voided = next(x for x in rows if x["status"] == "VOIDED")
    assert voided["diff"] is None                       # iptal edilen karşılaştırmaya katılmaz


def test_bmi_uses_current_height(client, db):
    pid, h, _ = new_patient(db, height=170)
    post_reading(client, h, pid, "WEIGHT", 70.0, _now() - timedelta(hours=1))
    db.execute(text("UPDATE Patients SET height_cm = 160 WHERE patient_id = :p"), {"p": pid})
    [row] = client.get(f"/api/patients/{pid}/readings?days=7", headers=h).json()
    assert row["bmi"] == 27.3                           # boy değişince yeniden hesaplanır


def test_history_custom_range(client, db):
    pid, h, _ = new_patient(db)
    post_reading(client, h, pid, "GLUCOSE", 100, _now() - timedelta(days=20), confirm_old_date=True)
    post_reading(client, h, pid, "GLUCOSE", 120, _now() - timedelta(days=2))
    d = (_now() - timedelta(days=21)).date().isoformat()
    e = (_now() - timedelta(days=19)).date().isoformat()
    rows = client.get(f"/api/patients/{pid}/readings?from={d}&to={e}", headers=h).json()
    assert [r["value_primary"] for r in rows] == [100]
    rows = client.get(f"/api/patients/{pid}/readings?days=7", headers=h).json()
    assert len(rows) == 1 and rows[0]["diff"] == 20     # dönem öncesi ölçümle karşılaştırılır
    bad = client.get(f"/api/patients/{pid}/readings?from={e}&to={d}", headers=h)
    assert bad.status_code == 422


# ================================================================ FR-33 / FR-53
def test_alert_creation_logs_new_and_notified(client, db):
    pid, h, _ = new_patient(db)
    rule_id = db.execute(text(
        "INSERT INTO AlertRules (patient_id, created_by_user_id, approved_by_user_id, name, reading_type, "
        "rule_kind, condition_params, severity, approval_status, source_reference) "
        "VALUES (:p, 2, 2, 'srs-esik', 'GLUCOSE', 'THRESHOLD', JSON_OBJECT('operator','>=','value',250), "
        "'WARNING', 'ACTIVE', 'test')"), {"p": pid}).lastrowid
    r = post_reading(client, h, pid, "GLUCOSE", 260, _now() - timedelta(minutes=5))
    [a] = r.json()["triggered_alerts"]
    assert a["status"] == "NOTIFIED"
    logs = db.execute(text("SELECT action_type, user_id, details FROM AuditLogs WHERE entity_type='Alerts' "
                           "AND entity_id=:a ORDER BY log_id"), {"a": a["alert_id"]}).mappings().all()
    assert [x["action_type"] for x in logs] == ["ALERT_CREATED", "ALERT_NOTIFIED"]
    assert all(x["user_id"] is None for x in logs)      # sistem adına
    assert f"kural #{rule_id}" in logs[0]["details"]


def test_audit_logs_cannot_be_updated_or_deleted(db):
    log_id = db.execute(text("SELECT MAX(log_id) FROM AuditLogs")).scalar()
    if log_id is None:
        db.execute(text("INSERT INTO AuditLogs (action_type, outcome) VALUES ('TEST', 'SUCCESS')"))
        log_id = db.execute(text("SELECT MAX(log_id) FROM AuditLogs")).scalar()
    with pytest.raises(DBAPIError, match="salt eklemelidir"):
        with db.begin_nested():
            db.execute(text("UPDATE AuditLogs SET details='x' WHERE log_id=:i"), {"i": log_id})
    with pytest.raises(DBAPIError, match="salt eklemelidir"):
        with db.begin_nested():
            db.execute(text("DELETE FROM AuditLogs WHERE log_id=:i"), {"i": log_id})


# ================================================================ FR-04 şifre
REG = {"full_name": "Kural Test", "email": "kural.test@test.local", "role": "BAKICI", "kvkk_consent": True}


def test_11_char_password_rejected_12_accepted(client):
    r = client.post("/api/auth/register", json={**REG, "password": "Abcdefgh123"})
    assert r.status_code == 422 and "12 karakter" in r.text
    assert client.post("/api/auth/register", json={**REG, "password": "Abcdefgh1234"}).status_code == 201


def test_password_reset_flow(client, db):
    _, _, uid = new_patient(db)
    email = db.execute(text("SELECT email FROM Users WHERE user_id=:u"), {"u": uid}).scalar()
    r = client.post("/api/auth/password-reset/request", json={"email": email})
    assert r.status_code == 200
    link = r.json()["dev_reset_link"]
    token = link.split("token=")[1]

    weak = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "kisa1"})
    assert weak.status_code == 422
    ok = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "YeniSifre20261"})
    assert ok.status_code == 200
    login = client.post("/api/auth/login", json={"email": email, "password": "YeniSifre20261"})
    assert login.status_code == 200
    again = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "BaskaSifre20261"})
    assert again.status_code == 400                     # tek kullanımlık
    actions = db.execute(text("SELECT action_type FROM AuditLogs WHERE user_id=:u"), {"u": uid}).scalars().all()
    assert "PASSWORD_RESET_REQUEST" in actions and "PASSWORD_RESET" in actions


def test_password_reset_unknown_email_gives_same_message(client):
    r = client.post("/api/auth/password-reset/request", json={"email": "yok-boyle-biri@test.local"})
    assert r.status_code == 200 and r.json()["dev_reset_link"] is None


def test_expired_reset_token_is_rejected(client):
    past = datetime.now(timezone.utc) - timedelta(minutes=31)
    token = jwt.encode({"sub": "3", "purpose": "password_reset", "fp": "x", "iat": past,
                        "exp": past + timedelta(minutes=30)}, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)
    r = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "YeniSifre20261"})
    assert r.status_code == 400 and "süresi dolmuş" in r.json()["detail"]


def test_reset_token_cannot_be_used_as_session(client):
    token = jwt.encode({"sub": "3", "purpose": "password_reset", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                       settings.JWT_SECRET, algorithm=JWT_ALGORITHM)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# ================================================================ FR-05 oturum
@pytest.mark.parametrize("email,minutes", [("doktor@demo.local", 15), ("admin@demo.local", 15),
                                           ("hasta@demo.local", 30), ("bakici@demo.local", 30)])
def test_session_timeout_depends_on_role(client, email, minutes):
    r = client.post("/api/auth/login", json={"email": email, "password": "Demo1234!Demo"})
    assert r.status_code == 200 and r.json()["expires_in_minutes"] == minutes
    payload = decode_access_token(r.json()["access_token"])
    assert payload["exp"] - payload["iat"] == minutes * 60


def test_each_request_renews_session(client, auth_header):
    r = client.get("/api/auth/me", headers=auth_header(SEED_USERS["doktor"]))
    renewed = r.headers.get("X-Session-Token")
    assert renewed and decode_access_token(renewed)["sub"] == "2"


def test_expired_session_is_rejected(client):
    token = create_access_token(2, "DOKTOR", expires_minutes=-1)
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and "süresi doldu" in r.json()["detail"]


# ================================================================ FR-08 / FR-09 / NFR-03
VALID_TCKN = "10000000146"


def test_crypto_roundtrip_and_randomness():
    a, b = encrypt_text(VALID_TCKN), encrypt_text(VALID_TCKN)
    assert a != b and decrypt_text(a) == decrypt_text(b) == VALID_TCKN
    assert VALID_TCKN.encode() not in a


def _patient_profile(**over):
    body = {"full_name": "Demo Hasta", "phone": "05550000000", "birth_date": "1948-03-02", "gender": "K",
            "height_cm": 165, "emergency_contact_name": "Ayşe Yılmaz", "emergency_contact_phone": "05551112233"}
    body.update(over)
    return body


def test_patient_updates_profile_and_identity_is_encrypted(client, db, auth_header):
    h = auth_header(SEED_USERS["hasta"])
    r = client.put("/api/profile", headers=h, json=_patient_profile(identity_no=VALID_TCKN))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["height_cm"] == 165 and body["emergency_contact_name"] == "Ayşe Yılmaz"
    assert body["identity_no_masked"] == "*********46"
    assert VALID_TCKN not in r.text
    raw = db.execute(text("SELECT identity_no_enc FROM Patients WHERE patient_id=1")).scalar()
    assert raw and VALID_TCKN.encode() not in bytes(raw) and decrypt_text(bytes(raw)) == VALID_TCKN
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='PROFILE_UPDATE' AND user_id=3")).scalar() == 1


@pytest.mark.parametrize("over", [{"height_cm": 99}, {"height_cm": 231}, {"identity_no": "12345678901"},
                                  {"emergency_contact_phone": None}])
def test_invalid_patient_profile_is_rejected(client, auth_header, over):
    r = client.put("/api/profile", headers=auth_header(SEED_USERS["hasta"]), json=_patient_profile(**over))
    assert r.status_code == 422


def test_doctor_updates_specialty_but_not_license(client, auth_header):
    h = auth_header(SEED_USERS["doktor"])
    before = client.get("/api/profile", headers=h).json()
    r = client.put("/api/profile", headers=h, json={"full_name": "Dr. Demo Hekim", "specialty": "Geriatri",
                                                   "institution": "KOSTÜ", "license_no": "DEGISMEZ"})
    assert r.status_code == 200
    assert r.json()["specialty"] == "Geriatri" and r.json()["license_no"] == before["license_no"]


# ================================================================ FR-27 / BR-16 sürümleme
def _rule(client, h, name="srs-surum"):
    r = client.post("/api/rules", headers=h, json={"name": name, "reading_type": "GLUCOSE", "rule_kind": "THRESHOLD",
                                                    "condition_params": {"operator": ">=", "value": 250},
                                                    "severity": "WARNING"})
    rid = r.json()["rule_id"]
    client.post(f"/api/rules/{rid}/validate", headers=h, json={"source_reference": "test"})
    client.post(f"/api/rules/{rid}/activate", headers=h)
    return rid


def test_rule_change_creates_new_version_and_retires_old(client, db, auth_header):
    h = auth_header(SEED_USERS["doktor"])
    v1 = _rule(client, h)
    r = client.post(f"/api/rules/{v1}/versions", headers=h,
                    json={"condition_params": {"operator": ">=", "value": 230}, "severity": "URGENT"})
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert v2["version"] == 2 and v2["approval_status"] == "DRAFT" and v2["name"] == "srs-surum"

    dup = client.post(f"/api/rules/{v1}/versions", headers=h,
                      json={"condition_params": {"operator": ">=", "value": 240}, "severity": "WARNING"})
    assert dup.status_code == 409                       # onay bekleyen sürüm varken ikincisi açılmaz

    client.post(f"/api/rules/{v2['rule_id']}/validate", headers=h, json={"source_reference": "test v2"})
    assert client.post(f"/api/rules/{v2['rule_id']}/activate", headers=h).status_code == 200
    statuses = dict(db.execute(text("SELECT version, approval_status FROM AlertRules WHERE name='srs-surum'")).all())
    assert statuses == {1: "RETIRED", 2: "ACTIVE"}


def test_new_version_params_are_validated(client, auth_header):
    h = auth_header(SEED_USERS["doktor"])
    v1 = _rule(client, h, "srs-surum-2")
    r = client.post(f"/api/rules/{v1}/versions", headers=h, json={"condition_params": {"n": 3}, "severity": "INFO"})
    assert r.status_code == 422


# ================================================================ FR-38 / FR-39 laboratuvar
def _lab(**over):
    body = {"test_name": "HbA1c", "result_value": 6.1, "unit": "%", "collected_at": "2026-12-01",
            "source": "Hastane laboratuvarı"}
    body.update(over)
    return body


def test_patient_can_add_own_lab_but_not_comment(client, auth_header):
    h = auth_header(SEED_USERS["hasta"])
    assert client.post(f"/api/patients/{PATIENT}/labs", headers=h, json=_lab()).status_code == 201
    r = client.post(f"/api/patients/{PATIENT}/labs", headers=h, json=_lab(doctor_comment="kendi yorumum"))
    assert r.status_code == 403


def test_caregiver_cannot_add_lab(client, auth_header):
    assert client.post(f"/api/patients/{PATIENT}/labs", headers=auth_header(SEED_USERS["bakici"]),
                       json=_lab()).status_code == 403


def test_unsupported_test_name_is_rejected(client, auth_header):
    r = client.post(f"/api/patients/{PATIENT}/labs", headers=auth_header(SEED_USERS["doktor"]),
                    json=_lab(test_name="Uydurma Test"))
    assert r.status_code == 422 and "desteklenen" in r.text


def test_supported_test_list(client, auth_header):
    names = [t["test_name"] for t in client.get("/api/labs/tests", headers=auth_header(SEED_USERS["hasta"])).json()]
    for required in ("HbA1c", "LDL kolesterol", "HDL kolesterol", "Trigliserit", "Kreatinin", "eGFR", "Hemoglobin"):
        assert required in names


def test_doctor_adds_comment_patient_cannot(client, db, auth_header):
    lab_id = client.post(f"/api/patients/{PATIENT}/labs", headers=auth_header(SEED_USERS["hasta"]),
                         json=_lab()).json()["lab_id"]
    r = client.patch(f"/api/labs/{lab_id}/comment", headers=auth_header(SEED_USERS["hasta"]),
                     json={"doctor_comment": "x"})
    assert r.status_code == 403
    r = client.patch(f"/api/labs/{lab_id}/comment", headers=auth_header(SEED_USERS["doktor"]),
                     json={"doctor_comment": "Önceki sonuçla benzer."})
    assert r.status_code == 200 and r.json()["doctor_comment"] == "Önceki sonuçla benzer."
    assert client.patch(f"/api/labs/{lab_id}/comment", headers=auth_header((5, "DOKTOR")),
                        json={"doctor_comment": "x"}).status_code == 403


# ================================================================ FR-07 hesap ve rol yönetimi
ADMIN = SEED_USERS["yonetici"]


def test_admin_lists_users_without_health_data(client, auth_header):
    r = client.get("/api/admin/users", headers=auth_header(ADMIN))
    assert r.status_code == 200
    rows = {u["email"]: u for u in r.json()}
    assert rows["hasta@demo.local"]["status"] == "ACTIVE" and rows["bekleyen@demo.local"]["status"] == "PENDING"
    assert set(rows["hasta@demo.local"]) == {"user_id", "full_name", "email", "role", "status", "created_at", "last_login_at"}
    assert client.get("/api/admin/users", headers=auth_header(SEED_USERS["doktor"])).status_code == 403


def test_suspend_ends_session_and_blocks_login_then_reactivate(client, db, auth_header):
    bakici = auth_header(SEED_USERS["bakici"])
    assert client.get("/api/auth/me", headers=bakici).status_code == 200
    r = client.post("/api/admin/users/4/suspend", headers=auth_header(ADMIN), json={"reason": "test"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert client.get("/api/auth/me", headers=bakici).status_code == 401          # açık oturum sonlandı
    login = client.post("/api/auth/login", json={"email": "bakici@demo.local", "password": "Demo1234!Demo"})
    assert login.status_code == 403 and "askıya" in login.json()["detail"]
    pending = [u["email"] for u in client.get("/api/admin/pending-users", headers=auth_header(ADMIN)).json()]
    assert "bakici@demo.local" not in pending                                       # onay listesine düşmez
    assert client.post("/api/admin/users/4/approve", headers=auth_header(ADMIN)).status_code == 409

    r = client.post("/api/admin/users/4/reactivate", headers=auth_header(ADMIN))
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert client.post("/api/auth/login", json={"email": "bakici@demo.local", "password": "Demo1234!Demo"}).status_code == 200
    actions = db.execute(text("SELECT action_type FROM AuditLogs WHERE entity_type='Users' AND entity_id=4")).scalars().all()
    assert "ACCOUNT_SUSPENDED" in actions and "ACCOUNT_REACTIVATED" in actions


def test_admin_cannot_suspend_own_account(client, auth_header):
    assert client.post("/api/admin/users/1/suspend", headers=auth_header(ADMIN)).status_code == 409


def test_reactivate_only_suspended(client, auth_header):
    assert client.post("/api/admin/users/6/reactivate", headers=auth_header(ADMIN)).status_code == 409  # bekleyen
    assert client.post("/api/admin/users/3/reactivate", headers=auth_header(ADMIN)).status_code == 409  # aktif


def test_role_change_is_removed(client, auth_header):
    # CR-07: rol değiştirme uç noktası kaldırıldı
    r = client.post("/api/admin/users/5/role", headers=auth_header(ADMIN), json={"role": "BAKICI"})
    assert r.status_code in (404, 405)


# ================================================================ CR-07 yönetici kurallara erişemez
def test_admin_cannot_list_or_retire_rules(client, db, auth_header):
    h = auth_header(ADMIN)
    assert client.get("/api/rules", headers=h).status_code == 403
    assert client.post("/api/rules/1/retire", headers=h).status_code == 403
    assert db.execute(text("SELECT approval_status FROM AlertRules WHERE rule_id = 1")).scalar() != "RETIRED"
    assert client.post("/api/rules", headers=h, json={"name": "yonetici kurali", "reading_type": "GLUCOSE",
                       "rule_kind": "THRESHOLD", "condition_params": {"operator": ">=", "value": 300},
                       "severity": "WARNING"}).status_code == 403
    assert client.post("/api/rules/2/validate", headers=h, json={"source_reference": "x yz"}).status_code == 403
    assert client.post("/api/rules/2/activate", headers=h).status_code == 403


# ================================================================ CR-07 doktor askıya alınırken hasta devri
def _active_doctor_of(db, pid):
    return list(db.execute(text("SELECT assignee_user_id FROM PatientAssignments WHERE patient_id = :p "
                                "AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"), {"p": pid}).scalars())


def test_suspending_doctor_with_patients_requires_transfer(client, db, auth_header):
    h = auth_header(ADMIN)
    assert client.get("/api/admin/users/2/active-patient-count", headers=h).json()["active_patients"] == 1
    r = client.post("/api/admin/users/2/suspend", headers=h, json={})
    assert r.status_code == 409 and "1 aktif hastası" in r.json()["detail"]
    assert db.execute(text("SELECT is_active FROM Users WHERE user_id = 2")).scalar() == 1


def test_suspending_doctor_transfers_patients(client, db, auth_header):
    h = auth_header(ADMIN)
    r = client.post("/api/admin/users/2/suspend", headers=h, json={"transfer_to_user_id": 5, "reason": "izin"})
    assert r.status_code == 200, r.text
    assert "1 hasta" in r.json()["message"]
    assert _active_doctor_of(db, 1) == [5]
    assert db.execute(text("SELECT is_active FROM Users WHERE user_id = 2")).scalar() == 0
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'PATIENTS_TRANSFERRED' "
                           "AND entity_id = 2")).scalar() == 1
    # yeni doktor hastayı görür
    assert client.get("/api/patients/1/readings?days=7", headers=auth_header((5, "DOKTOR"))).status_code == 200


def test_transfer_releases_alerts_under_review_to_new_doctor(client, db, auth_header):
    # Nisa'nın #57 incelemesi: askıya alınan doktorun "Ele al" dediği uyarı yeni doktora düşmeli
    doc1, doc2 = auth_header((2, "DOKTOR")), auth_header((5, "DOKTOR"))
    hasta = auth_header(SEED_USERS["hasta"])
    db.execute(text("UPDATE AlertRules SET approval_status = 'ACTIVE', approved_by_user_id = 2, "
                    "source_reference = 'ADA 2026' WHERE rule_id = 1"))
    r = client.post("/api/patients/1/readings", headers=hasta, json={"reading_type": "GLUCOSE", "value_primary": 300,
                    "unit": "mg/dL", "measured_at": "2026-12-30T08:00:00"})
    assert r.status_code == 201, r.text
    aid = db.execute(text("SELECT alert_id FROM Alerts WHERE patient_id = 1 AND status <> 'RESOLVED' "
                          "ORDER BY alert_id DESC LIMIT 1")).scalar()
    assert client.post(f"/api/alerts/{aid}/take", headers=doc1).status_code == 200
    assert client.get("/api/alerts/summary", headers=doc2).json()["badge"] == 0

    r = client.post("/api/admin/users/2/suspend", headers=auth_header(ADMIN), json={"transfer_to_user_id": 5})
    assert r.status_code == 200, r.text

    status, reviewer = db.execute(text("SELECT status, reviewed_by_user_id FROM Alerts WHERE alert_id = :a"),
                                  {"a": aid}).one()
    assert (status, reviewer) == ("ACKNOWLEDGED", None)
    assert client.get("/api/alerts/summary", headers=doc2).json()["badge"] >= 1
    assert client.post(f"/api/alerts/{aid}/take", headers=doc2).status_code == 200   # yeni doktor ele alabilir
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ALERT_REVIEW_RELEASED' "
                           "AND entity_id = :a"), {"a": aid}).scalar() == 1


def test_transfer_target_must_be_another_active_doctor(client, auth_header):
    h = auth_header(ADMIN)
    assert client.post("/api/admin/users/2/suspend", headers=h, json={"transfer_to_user_id": 2}).status_code == 422
    assert client.post("/api/admin/users/2/suspend", headers=h, json={"transfer_to_user_id": 4}).status_code == 422
    assert client.post("/api/admin/users/2/suspend", headers=h, json={"transfer_to_user_id": 999999}).status_code == 422


def test_doctor_without_patients_is_suspended_directly(client, auth_header):
    r = client.post("/api/admin/users/5/suspend", headers=auth_header(ADMIN), json={})
    assert r.status_code == 200


# ================================================================ CR-07 sıfırlama bağlantısı
def test_admin_creates_single_use_reset_link(client, db, auth_header):
    r = client.post("/api/admin/users/3/reset-link", headers=auth_header(ADMIN))
    assert r.status_code == 200, r.text
    token = r.json()["link"].split("token=")[1]
    assert r.json()["valid_hours"] == settings.ADMIN_RESET_LINK_HOURS
    ok = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "YeniSifre2027x"})
    assert ok.status_code == 200
    again = client.post("/api/auth/password-reset/confirm", json={"token": token, "new_password": "BaskaSifre2027y"})
    assert again.status_code == 400                           # tek kullanımlık
    assert client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "YeniSifre2027x"}).status_code == 200
    assert db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'PASSWORD_RESET_LINK_CREATED' "
                           "AND entity_id = 3 AND user_id = 1")).scalar() == 1


def test_reset_link_rules(client, auth_header):
    h = auth_header(ADMIN)
    assert client.post("/api/admin/users/1/reset-link", headers=h).status_code == 409   # kendisi
    assert client.post("/api/admin/users/6/reset-link", headers=h).status_code == 409   # pasif hesap
    for who in ("doktor", "hasta", "bakici"):
        assert client.post("/api/admin/users/3/reset-link", headers=auth_header(SEED_USERS[who])).status_code == 403


def test_history_can_be_filtered_by_type(client, db):
    pid, h, _ = new_patient(db)
    post_reading(client, h, pid, "GLUCOSE", 100, _now() - timedelta(hours=3))
    post_reading(client, h, pid, "HEART_RATE", 70, _now() - timedelta(hours=2))
    rows = client.get(f"/api/patients/{pid}/readings?days=7&reading_type=HEART_RATE", headers=h).json()
    assert [r["reading_type"] for r in rows] == ["HEART_RATE"]
    assert client.get(f"/api/patients/{pid}/readings?days=7&reading_type=XYZ", headers=h).status_code == 422
