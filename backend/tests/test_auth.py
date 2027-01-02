"""DC-03: kayıt ve giriş testleri (veritabanı gerekir).

Seed hesapları: hasta@demo.local / doktor@demo.local ... şifre Demo1234!Demo
"""
from sqlalchemy import text

PATIENT = {
    "full_name": "Test Hasta",
    "email": "yeni.hasta@test.local",
    "password": "GuvenliSifre2026",
    "role": "HASTA",
    "kvkk_consent": True,
    "birth_date": "1950-05-10",
    "height_cm": 165,
}


def _count(db, sql, **params):
    return db.execute(text(sql), params).scalar()


# ---------------------------------------------------------------- kayıt
def test_register_patient_creates_active_account(client, db):
    # CR-08: hasta hesabı yönetici onayı beklemeden açılır
    r = client.post("/api/auth/register", json=PATIENT)
    assert r.status_code == 201
    uid = r.json()["user_id"]
    assert _count(db, "SELECT is_active FROM Users WHERE user_id = :u", u=uid) == 1
    assert _count(db, "SELECT COUNT(*) FROM Patients WHERE user_id = :u AND kvkk_consent_at IS NOT NULL", u=uid) == 1
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'KVKK_CONSENT' AND user_id = :u", u=uid) == 1


def test_password_is_stored_hashed(client, db):
    uid = client.post("/api/auth/register", json=PATIENT).json()["user_id"]
    stored = db.execute(text("SELECT password_hash FROM Users WHERE user_id = :u"), {"u": uid}).scalar()
    assert stored != PATIENT["password"] and stored.startswith("$2b$")


def test_register_caregiver_logs_kvkk_consent(client, db):
    body = {**PATIENT, "email": "bakici2@test.local", "role": "BAKICI"}
    del body["birth_date"], body["height_cm"]
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201
    uid = r.json()["user_id"]
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'KVKK_CONSENT' AND user_id = :u", u=uid) == 1


def test_register_doctor_with_license(client, db):
    body = {**PATIENT, "email": "dr.yeni@test.local", "role": "DOKTOR",
            "license_no": "TEST-998877", "specialty": "Dahiliye"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201
    assert _count(db, "SELECT COUNT(*) FROM Doctors WHERE license_no = 'TEST-998877'") == 1


def test_admin_role_cannot_be_requested(client):
    r = client.post("/api/auth/register", json={**PATIENT, "role": "YONETICI"})
    assert r.status_code == 422


def test_doctor_without_license_is_rejected(client):
    body = {**PATIENT, "email": "dr.ruhsatsiz@test.local", "role": "DOKTOR", "specialty": "Dahiliye"}
    assert client.post("/api/auth/register", json=body).status_code == 422


def test_register_without_kvkk_consent_is_rejected(client):
    assert client.post("/api/auth/register", json={**PATIENT, "kvkk_consent": False}).status_code == 422


def test_patient_without_height_is_rejected(client):
    body = {**PATIENT}
    del body["height_cm"]
    assert client.post("/api/auth/register", json=body).status_code == 422


def test_weak_password_is_rejected(client):
    assert client.post("/api/auth/register", json={**PATIENT, "password": "sadeceharfdenolusan"}).status_code == 422


def test_duplicate_email_is_rejected(client):
    body = {**PATIENT, "email": "hasta@demo.local"}
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_duplicate_license_is_rejected(client, db):
    existing = db.execute(text("SELECT license_no FROM Doctors LIMIT 1")).scalar()
    body = {**PATIENT, "email": "dr.kopya@test.local", "role": "DOKTOR",
            "license_no": existing, "specialty": "Dahiliye"}
    assert client.post("/api/auth/register", json=body).status_code == 409


# ---------------------------------------------------------------- giriş
def test_login_success_returns_token_and_me_works(client, db):
    r = client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["role"] == "HASTA"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "hasta@demo.local"
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type='LOGIN' AND outcome='SUCCESS' AND user_id=3") >= 1


def test_login_email_is_case_insensitive(client):
    r = client.post("/api/auth/login", json={"email": "HASTA@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 200


def test_login_wrong_password_increments_counter(client, db):
    r = client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "yanlis123"})
    assert r.status_code == 401
    assert _count(db, "SELECT failed_login_count FROM Users WHERE user_id = 3") == 1
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type='LOGIN' AND outcome='FAILURE' AND user_id=3") >= 1


def test_unknown_email_gives_same_error(client):
    r = client.post("/api/auth/login", json={"email": "yok@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 401
    assert r.json()["detail"] == "E-posta veya şifre hatalı."


def test_five_wrong_passwords_lock_account(client):
    for _ in range(5):
        client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "yanlis123"})
    # Doğru şifre bile kilitliyken kabul edilmez.
    r = client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 423


def test_inactive_account_cannot_login(client):
    # seed: bekleyen@demo.local onay bekleyen (pasif) hesap
    r = client.post("/api/auth/login", json={"email": "bekleyen@demo.local", "password": "Demo1234!Demo"})
    assert r.status_code == 403
    assert "onay" in r.json()["detail"]


def test_new_patient_and_caregiver_can_login_right_after_register(client):
    # CR-08
    caregiver = {"full_name": "Yeni Yakın", "email": "yeni.yakin@test.local", "password": "GuvenliSifre2026",
                 "role": "BAKICI", "kvkk_consent": True}
    for body in (PATIENT, caregiver):
        r = client.post("/api/auth/register", json=body)
        assert r.status_code == 201 and "giriş yapabilirsiniz" in r.json()["message"]
        login = client.post("/api/auth/login", json={"email": body["email"], "password": body["password"]})
        assert login.status_code == 200


def test_new_doctor_waits_for_admin_approval(client, db):
    # CR-08: yalnızca doktor hesabı onaya tabi (ruhsat kontrolü)
    doctor = {"full_name": "Dr. Yeni", "email": "dr.yeni.cr08@test.local", "password": "GuvenliSifre2026",
              "role": "DOKTOR", "kvkk_consent": True, "license_no": "CR08-TEST-1", "specialty": "Dahiliye"}
    r = client.post("/api/auth/register", json=doctor)
    assert r.status_code == 201 and "yönetici" in r.json()["message"]
    assert _count(db, "SELECT is_active FROM Users WHERE user_id = :u", u=r.json()["user_id"]) == 0
    login = client.post("/api/auth/login", json={"email": doctor["email"], "password": doctor["password"]})
    assert login.status_code == 403 and "onay" in login.json()["detail"]


def test_successful_login_resets_counter(client, db):
    client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "yanlis123"})
    client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "Demo1234!Demo"})
    assert _count(db, "SELECT failed_login_count FROM Users WHERE user_id = 3") == 0


def test_me_without_token_returns_401(client):
    assert client.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------- CR-09 beni hatırla
def _token_days(token: str) -> float:
    import jwt as _jwt
    p = _jwt.decode(token, options={"verify_signature": False})
    return (p["exp"] - p["iat"]) / 86400


def _login(client, email, remember):
    return client.post(
        "/api/auth/login", json={"email": email, "password": "Demo1234!Demo", "remember_me": remember}
    )


def test_remember_me_gives_patient_long_session_and_renewal_keeps_it(client):
    r = _login(client, "hasta@demo.local", True)
    assert r.status_code == 200
    data = r.json()
    assert data["expires_in_minutes"] == 30 * 24 * 60
    assert _token_days(data["access_token"]) > 29
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200
    assert _token_days(me.headers["X-Session-Token"]) > 29       # kayan oturumda da uzun kalır


def test_remember_me_works_for_caregiver(client):
    data = _login(client, "bakici@demo.local", True).json()
    assert data["expires_in_minutes"] == 30 * 24 * 60


def test_remember_me_is_ignored_for_doctor_and_admin(client):
    for email in ("doktor@demo.local", "admin@demo.local"):
        data = _login(client, email, True).json()
        assert data["expires_in_minutes"] == 15
        assert _token_days(data["access_token"]) < 0.02
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
        assert _token_days(me.headers["X-Session-Token"]) < 0.02


def test_without_remember_me_patient_session_stays_30_minutes(client):
    data = _login(client, "hasta@demo.local", False).json()
    assert data["expires_in_minutes"] == 30
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert _token_days(me.headers["X-Session-Token"]) < 0.03


def test_remembered_session_is_cut_when_account_is_deactivated(client, db):
    data = _login(client, "hasta@demo.local", True).json()
    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = 3"))
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 401


def test_background_refresh_does_not_extend_session(client):
    # CR-09 / FR-05: 30 sn'lik rozet yenilemesi oturumu uzatmamalı; kullanıcı isteği uzatır.
    data = _login(client, "doktor@demo.local", False).json()
    auth = {"Authorization": f"Bearer {data['access_token']}"}
    bg = client.get("/api/alerts/summary", headers={**auth, "X-Background-Refresh": "1"})
    assert bg.status_code == 200 and "X-Session-Token" not in bg.headers
    fg = client.get("/api/alerts/summary", headers=auth)
    assert fg.status_code == 200 and "X-Session-Token" in fg.headers


# ---------------------------------------------------------------- İ-7 şifre değiştirme
def _auth(client, email, password="Demo1234!Demo"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_user_changes_own_password(client, db):
    h = _auth(client, "hasta@demo.local")
    r = client.post("/api/auth/change-password", headers=h,
                    json={"current_password": "Demo1234!Demo", "new_password": "YeniSifre2027x"})
    assert r.status_code == 200, r.text
    old = client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "Demo1234!Demo"})
    assert old.status_code == 401
    assert client.post("/api/auth/login", json={"email": "hasta@demo.local", "password": "YeniSifre2027x"}).status_code == 200
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type='PASSWORD_CHANGE' AND outcome='SUCCESS' AND user_id=3") == 1


def test_change_password_needs_correct_current_password(client, db):
    h = _auth(client, "doktor@demo.local")
    r = client.post("/api/auth/change-password", headers=h,
                    json={"current_password": "yanlis-sifre-1", "new_password": "YeniSifre2027x"})
    assert r.status_code == 400 and "yanlış" in r.json()["detail"]
    assert _count(db, "SELECT COUNT(*) FROM AuditLogs WHERE action_type='PASSWORD_CHANGE' AND outcome='DENIED' AND user_id=2") == 1


def test_change_password_rules_and_same_password(client):
    h = _auth(client, "bakici@demo.local")
    weak = client.post("/api/auth/change-password", headers=h,
                       json={"current_password": "Demo1234!Demo", "new_password": "kisa1"})
    assert weak.status_code == 422
    same = client.post("/api/auth/change-password", headers=h,
                       json={"current_password": "Demo1234!Demo", "new_password": "Demo1234!Demo"})
    assert same.status_code == 422


def test_change_password_requires_login(client):
    r = client.post("/api/auth/change-password", json={"current_password": "x", "new_password": "YeniSifre2027x"})
    assert r.status_code == 401
