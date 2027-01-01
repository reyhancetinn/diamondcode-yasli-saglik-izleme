"""E1/E2: bakıcı izinleri testleri (FR-11, FR-12, FR-42, BR-24).

Seed durumu:
- patient 1 = hasta@demo.local (user 3)
- bakici    = user 4; assignment 2 ile ACTIVE: ölçüm görme, uyarı alma, ölçüm girme AÇIK;
              laboratuvar KAPALI, EKG izni API dışında
- doktor    = user 2 (assignment 1, DOCTOR) ; doktor2 = user 5 (atanmamış)
- patient 2 = user 6 (seed'de pasif); testlerde etkinleştirilir (işlem sonunda geri alınır)
"""
import pytest
from sqlalchemy import text

from app.api.deps import check_caregiver_permission
from app.core.security import create_access_token
from tests.conftest import SEED_USERS

HASTA = SEED_USERS["hasta"]
BAKICI = SEED_USERS["bakici"]
DOKTOR = SEED_USERS["doktor"]
YONETICI = SEED_USERS["yonetici"]
SEED_CAREGIVER_ASSIGNMENT = 2
SEED_DOCTOR_ASSIGNMENT = 1

PERMS = ["can_view_readings", "can_view_labs", "can_receive_alerts", "can_enter_readings"]


# ------------------------------------------------------------------ yardımcılar
def _new_caregiver(db, email="yeni.bakici@test.local", active=True, role_id=3) -> int:
    res = db.execute(
        text(
            "INSERT INTO Users (role_id, email, password_hash, full_name, is_active) "
            "VALUES (:r, :e, 'x', 'Yeni Bakıcı', :a)"
        ),
        {"r": role_id, "e": email, "a": 1 if active else 0},
    )
    return int(res.lastrowid)


def _second_patient_header(db) -> dict:
    """Seed'deki pasif ikinci hastayı etkinleştirir ve onun için belirteç üretir."""
    db.execute(text("UPDATE Users SET is_active = 1 WHERE user_id = 6"))
    return {"Authorization": f"Bearer {create_access_token(6, 'HASTA')}"}


def _grant(client, header, caregiver_id, **perms):
    return client.post(
        "/api/patients/me/caregivers", headers=header, json={"caregiver_user_id": caregiver_id, **perms}
    )


def _audit_count(db, action, entity_id=None):
    sql = "SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"
    params = {"a": action}
    if entity_id is not None:
        sql += " AND entity_id = :e"
        params["e"] = entity_id
    return db.execute(text(sql), params).scalar()


# ------------------------------------------------------------------ arama (E1)
def test_patient_finds_active_caregiver_by_email(client, auth_header):
    r = client.get("/api/caregivers/search", params={"email": "bakici@demo.local"}, headers=auth_header(HASTA))
    assert r.status_code == 200, r.text
    assert r.json() == {"user_id": 4, "full_name": "Demo Bakıcı", "email": "bakici@demo.local"}


def test_search_ignores_case_and_spaces(client, auth_header):
    r = client.get("/api/caregivers/search", params={"email": "  BAKICI@Demo.Local "}, headers=auth_header(HASTA))
    assert r.status_code == 200 and r.json()["user_id"] == 4


@pytest.mark.parametrize("email", ["doktor@demo.local", "hasta@demo.local", "admin@demo.local", "yok@demo.local"])
def test_search_does_not_find_non_caregivers(client, auth_header, email):
    r = client.get("/api/caregivers/search", params={"email": email}, headers=auth_header(HASTA))
    assert r.status_code == 404


def test_search_does_not_find_inactive_caregiver(client, db, auth_header):
    _new_caregiver(db, "pasif.bakici@test.local", active=False)
    r = client.get("/api/caregivers/search", params={"email": "pasif.bakici@test.local"}, headers=auth_header(HASTA))
    assert r.status_code == 404


def test_search_is_exact_match_only(client, auth_header):
    r = client.get("/api/caregivers/search", params={"email": "bakici"}, headers=auth_header(HASTA))
    assert r.status_code == 422  # e-posta biçimi değil
    r = client.get("/api/caregivers/search", params={"email": "bakici@demo"}, headers=auth_header(HASTA))
    assert r.status_code == 404  # kısmi eşleşme yok


def test_search_invalid_email_is_rejected(client, auth_header):
    assert client.get("/api/caregivers/search", params={"email": "ab"}, headers=auth_header(HASTA)).status_code == 422
    assert client.get("/api/caregivers/search", headers=auth_header(HASTA)).status_code == 422


@pytest.mark.parametrize("who", [BAKICI, DOKTOR, YONETICI])
def test_search_forbidden_for_other_roles(client, auth_header, who):
    r = client.get("/api/caregivers/search", params={"email": "bakici@demo.local"}, headers=auth_header(who))
    assert r.status_code == 403


def test_search_requires_login(client):
    assert client.get("/api/caregivers/search", params={"email": "bakici@demo.local"}).status_code == 401


# ------------------------------------------------------------------ listeleme
def test_patient_lists_own_caregivers(client, auth_header):
    r = client.get("/api/patients/me/caregivers", headers=auth_header(HASTA))
    assert r.status_code == 200
    rows = r.json()
    assert [x["assignment_id"] for x in rows] == [SEED_CAREGIVER_ASSIGNMENT]
    seed = rows[0]
    assert seed["caregiver_email"] == "bakici@demo.local" and seed["status"] == "ACTIVE"
    assert seed["can_view_readings"] and seed["can_receive_alerts"] and seed["can_enter_readings"]
    assert "can_view_ecg" not in seed and not seed["can_view_labs"]


def test_second_patient_does_not_see_other_patients_caregivers(client, db):
    header = _second_patient_header(db)
    assert client.get("/api/patients/me/caregivers", headers=header).json() == []


@pytest.mark.parametrize("who", [BAKICI, DOKTOR, YONETICI])
def test_list_forbidden_for_other_roles(client, auth_header, who):
    assert client.get("/api/patients/me/caregivers", headers=auth_header(who)).status_code == 403


# ------------------------------------------------------------------ izin verme
def test_grant_defaults_all_permissions_off(client, db, auth_header):
    cid = _new_caregiver(db)
    r = _grant(client, auth_header(HASTA), cid)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "ACTIVE" and body["caregiver_user_id"] == cid
    assert all(body[p] is False for p in PERMS)                      # BR-24: hepsi kapalı
    granted_by = db.execute(
        text("SELECT granted_by_user_id FROM PatientAssignments WHERE assignment_id = :i"),
        {"i": body["assignment_id"]},
    ).scalar()
    assert granted_by == 3                                           # izni hasta verdi
    assert _audit_count(db, "CAREGIVER_GRANT", body["assignment_id"]) == 1


def test_grant_with_selected_permissions(client, db, auth_header):
    cid = _new_caregiver(db)
    r = _grant(client, auth_header(HASTA), cid, can_view_labs=True, can_enter_readings=True)
    assert r.status_code == 201
    body = r.json()
    assert body["can_view_labs"] and body["can_enter_readings"]
    assert not body["can_view_readings"] and not body["can_receive_alerts"]


def test_grant_twice_to_same_caregiver_is_conflict(client, auth_header):
    r = _grant(client, auth_header(HASTA), 4)        # seed'de zaten aktif
    assert r.status_code == 409


@pytest.mark.parametrize("make", ["doctor", "patient", "inactive", "missing"])
def test_grant_only_to_active_caregiver_accounts(client, db, auth_header, make):
    target = {
        "doctor": 2,
        "patient": 3,
        "inactive": lambda: _new_caregiver(db, "pasif2@test.local", active=False),
        "missing": 999999,
    }[make]
    cid = target() if callable(target) else target
    assert _grant(client, auth_header(HASTA), cid).status_code == 404


def test_grant_invalid_body_is_rejected(client, auth_header):
    r = client.post("/api/patients/me/caregivers", headers=auth_header(HASTA), json={})
    assert r.status_code == 422
    r = client.post(
        "/api/patients/me/caregivers", headers=auth_header(HASTA),
        json={"caregiver_user_id": "abc"},
    )
    assert r.status_code == 422


@pytest.mark.parametrize("who", [BAKICI, DOKTOR, YONETICI])
def test_grant_forbidden_for_other_roles(client, db, auth_header, who):
    cid = _new_caregiver(db)
    assert _grant(client, auth_header(who), cid).status_code == 403


# ------------------------------------------------------------------ izin değiştirme
def test_patch_changes_only_given_permissions(client, db, auth_header):
    r = client.patch(
        f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}", headers=auth_header(HASTA),
        json={"can_view_labs": True, "can_enter_readings": False},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["can_view_labs"] is True and body["can_enter_readings"] is False
    assert body["can_view_readings"] is True and body["can_receive_alerts"] is True   # dokunulmadı
    assert _audit_count(db, "CAREGIVER_UPDATE", SEED_CAREGIVER_ASSIGNMENT) == 1


def test_patch_empty_body_is_rejected(client, auth_header):
    r = client.patch(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}", headers=auth_header(HASTA), json={})
    assert r.status_code == 422


def test_patch_invalid_value_is_rejected(client, auth_header):
    r = client.patch(
        f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}", headers=auth_header(HASTA),
        json={"can_view_labs": "belki"},
    )
    assert r.status_code == 422


def test_patch_other_patients_assignment_is_403_and_audited(client, db, auth_header):
    header = _second_patient_header(db)
    r = client.patch(
        f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}", headers=header, json={"can_view_labs": True}
    )
    assert r.status_code == 403
    unchanged = db.execute(
        text("SELECT can_view_labs FROM PatientAssignments WHERE assignment_id = :i"),
        {"i": SEED_CAREGIVER_ASSIGNMENT},
    ).scalar()
    assert unchanged == 0
    denied = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='ACCESS_DENIED' AND user_id=6 AND entity_id=:i"),
        {"i": SEED_CAREGIVER_ASSIGNMENT},
    ).scalar()
    assert denied == 1


def test_patient_cannot_touch_doctor_assignment(client, auth_header):
    for call in (
        lambda: client.patch(
            f"/api/caregiverassignments/{SEED_DOCTOR_ASSIGNMENT}", headers=auth_header(HASTA),
            json={"can_view_labs": False},
        ),
        lambda: client.post(f"/api/caregiverassignments/{SEED_DOCTOR_ASSIGNMENT}/revoke", headers=auth_header(HASTA)),
    ):
        assert call().status_code == 403


def test_patch_unknown_assignment_is_404(client, auth_header):
    r = client.patch("/api/caregiverassignments/999999", headers=auth_header(HASTA), json={"can_view_labs": True})
    assert r.status_code == 404


@pytest.mark.parametrize("who", [BAKICI, DOKTOR, YONETICI])
def test_patch_forbidden_for_other_roles(client, auth_header, who):
    r = client.patch(
        f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}", headers=auth_header(who),
        json={"can_view_labs": True},
    )
    assert r.status_code == 403


# ------------------------------------------------------------------ izin geri alma
def test_revoke_ends_assignment_and_keeps_history(client, db, auth_header):
    r = client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=auth_header(HASTA))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ENDED" and body["end_date"] is not None
    assert body["start_date"] <= body["end_date"]
    assert db.execute(text("SELECT COUNT(*) FROM PatientAssignments WHERE assignment_id = 2")).scalar() == 1  # silinmedi
    assert _audit_count(db, "CAREGIVER_REVOKE", SEED_CAREGIVER_ASSIGNMENT) == 1


def test_revoked_caregiver_loses_access_immediately(client, auth_header):
    before = client.get("/api/patients/1/readings", headers=auth_header(BAKICI))
    assert before.status_code == 200
    client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=auth_header(HASTA))
    after = client.get("/api/patients/1/readings", headers=auth_header(BAKICI))
    assert after.status_code == 403
    assert client.get("/api/caregiver/patients", headers=auth_header(BAKICI)).json() == []


def test_revoke_twice_is_conflict_and_edit_after_revoke_is_conflict(client, auth_header):
    url = f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}"
    assert client.post(url + "/revoke", headers=auth_header(HASTA)).status_code == 200
    assert client.post(url + "/revoke", headers=auth_header(HASTA)).status_code == 409
    assert client.patch(url, headers=auth_header(HASTA), json={"can_view_labs": True}).status_code == 409


def test_regrant_same_day_reactivates_with_fresh_permissions(client, auth_header):
    client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=auth_header(HASTA))
    r = _grant(client, auth_header(HASTA), 4, can_view_labs=True)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "ACTIVE" and body["end_date"] is None
    assert body["can_view_labs"] and not body["can_view_readings"]        # eski izinler taşınmaz


def test_revoke_other_patients_assignment_is_403(client, db, auth_header):
    header = _second_patient_header(db)
    assert client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=header).status_code == 403
    assert db.execute(text("SELECT status FROM PatientAssignments WHERE assignment_id = 2")).scalar() == "ACTIVE"


@pytest.mark.parametrize("who", [BAKICI, DOKTOR, YONETICI])
def test_revoke_forbidden_for_other_roles(client, auth_header, who):
    r = client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=auth_header(who))
    assert r.status_code == 403


# ------------------------------------------------------------------ bakıcı paneli (E2)
def test_caregiver_sees_own_patients_with_permissions(client, auth_header):
    r = client.get("/api/caregiver/patients", headers=auth_header(BAKICI))
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["patient_id"] == 1 and row["patient_name"] == "Demo Hasta"
    assert row["can_view_readings"] and row["can_receive_alerts"] and row["can_enter_readings"]
    assert "can_view_ecg" not in row and not row["can_view_labs"]


def test_caregiver_response_has_no_health_data(client, auth_header):
    row = client.get("/api/caregiver/patients", headers=auth_header(BAKICI)).json()[0]
    assert set(row) == {"assignment_id", "patient_id", "patient_name", "start_date", *PERMS}


def test_new_grant_appears_for_that_caregiver_only(client, db, auth_header):
    cid = _new_caregiver(db)
    _grant(client, auth_header(HASTA), cid, can_view_labs=True)
    own = {"Authorization": f"Bearer {create_access_token(cid, 'BAKICI')}"}
    rows = client.get("/api/caregiver/patients", headers=own).json()
    assert [r["patient_id"] for r in rows] == [1] and rows[0]["can_view_labs"]
    # seed bakıcısı etkilenmez
    assert len(client.get("/api/caregiver/patients", headers=auth_header(BAKICI)).json()) == 1


@pytest.mark.parametrize("who", [HASTA, DOKTOR, YONETICI])
def test_caregiver_patients_forbidden_for_other_roles(client, auth_header, who):
    assert client.get("/api/caregiver/patients", headers=auth_header(who)).status_code == 403


def test_caregiver_patients_requires_login(client):
    assert client.get("/api/caregiver/patients").status_code == 401


# ------------------------------------------------------------------ ortak yardımcı (deps.py)
def test_check_caregiver_permission_helper(db):
    assert check_caregiver_permission(db, 4, 1, "can_receive_alerts") is True
    assert check_caregiver_permission(db, 4, 1, "can_view_labs") is False        # kapalı izin
    assert check_caregiver_permission(db, 5, 1, "can_view_readings") is False    # atanmamış kişi
    assert check_caregiver_permission(db, 4, 999, "can_view_readings") is False  # başka hasta


def test_check_caregiver_permission_ignores_ended_assignment(client, db, auth_header):
    client.post(f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}/revoke", headers=auth_header(HASTA))
    assert check_caregiver_permission(db, 4, 1, "can_view_readings") is False


def test_check_caregiver_permission_rejects_unknown_permission(db):
    with pytest.raises(ValueError):
        check_caregiver_permission(db, 4, 1, "can_view_readings = 1 OR 1")


def test_ecg_permission_rejected(client, db, auth_header):
    """TC-152: geçerli izinle birlikte gönderilse bile EKG yetkisi verilemez."""
    headers = auth_header(HASTA)
    cid = _new_caregiver(db)
    result = _grant(client, headers, cid, can_view_ecg=True, can_view_labs=True)
    assert result.status_code == 422
    assert _grant(client, headers, cid, can_view_labs=True).status_code == 201

    url = f"/api/caregiverassignments/{SEED_CAREGIVER_ASSIGNMENT}"
    result = client.patch(url, headers=headers, json={"can_view_ecg": True, "can_view_labs": True})
    assert result.status_code == 422
    assert check_caregiver_permission(db, 4, 1, "can_view_labs") is False
    with pytest.raises(ValueError):
        check_caregiver_permission(db, 4, 1, "can_view_ecg")


def test_legacy_ecg_permission_hidden(client, db, auth_header):
    """TC-152: eski kayıtta açık olsa da iki ekranın yanıtında EKG bulunmaz."""
    db.execute(text("UPDATE PatientAssignments SET can_view_ecg = 1 WHERE assignment_id = 2"))
    patient = client.get("/api/patients/me/caregivers", headers=auth_header(HASTA))
    caregiver = client.get("/api/caregiver/patients", headers=auth_header(BAKICI))
    assert "can_view_ecg" not in patient.json()[0]
    assert "can_view_ecg" not in caregiver.json()[0]
    result = client.patch("/api/caregiverassignments/2", headers=auth_header(HASTA),
                          json={"can_view_labs": True})
    assert result.status_code == 200
    assert db.execute(text("SELECT can_view_ecg FROM PatientAssignments WHERE assignment_id = 2")).scalar() == 0
