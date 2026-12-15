"""DC-10: laboratuvar sonuçları testleri (FR-38, FR-39).

Seed durumu:
- patient 1   = hasta@demo.local (user 3)
- hasta        = kendi sonucunu girebilir (doktor yorumu hariç) ve görebilir
- doktor       = user 2, patient 1'e ATANMIŞ (DOCTOR) -> girebilir ve görebilir
- bakici       = user 4, CAREGIVER; can_view_labs = 0 -> laboratuvarı GÖREMEZ
- doktor2      = user 5, atanmamış -> göremez/giremez
"""
from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1
UNASSIGNED_DOCTOR = (5, "DOKTOR")


def _lab(**over):
    body = {
        "test_name": "HbA1c",
        "result_value": 7.2,
        "unit": "%",
        "collected_at": "2026-12-01",
        "source": "Demo Laboratuvarı",
        "ref_range_low": 4.0,
        "ref_range_high": 6.0,
        "doctor_comment": "Hedefin üzerinde.",
    }
    body.update(over)
    return body


def _post(client, header, body=None, patient=PATIENT):
    return client.post(f"/api/patients/{patient}/labs", headers=header, json=body or _lab())


def _get(client, header, patient=PATIENT):
    return client.get(f"/api/patients/{patient}/labs", headers=header)


# --------------------------------------------------------------- ekleme (yetki)
def test_assigned_doctor_can_create(client, db, auth_header):
    r = _post(client, auth_header(SEED_USERS["doktor"]))
    assert r.status_code == 201, r.text
    assert r.json()["test_name"] == "HbA1c"
    logged = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='LAB_CREATE' AND entity_id=:i"),
        {"i": r.json()["lab_id"]},
    ).scalar()
    assert logged == 1


def test_patient_can_create_own_without_doctor_comment(client, auth_header):
    # FR-38 / BR-26: hasta kendi sonucunu girer; doktor yorumunu yalnızca atanmış doktor yazar.
    assert _post(client, auth_header(SEED_USERS["hasta"]), _lab(doctor_comment=None)).status_code == 201
    assert _post(client, auth_header(SEED_USERS["hasta"])).status_code == 403


def test_caregiver_cannot_create(client, auth_header):
    assert _post(client, auth_header(SEED_USERS["bakici"])).status_code == 403


def test_unassigned_doctor_cannot_create(client, auth_header):
    assert _post(client, auth_header(UNASSIGNED_DOCTOR)).status_code == 403


def test_admin_cannot_create(client, auth_header):
    assert _post(client, auth_header(SEED_USERS["yonetici"])).status_code == 403


def test_create_without_token_is_401(client):
    assert _post(client, {}).status_code == 401


def test_create_unknown_patient_is_404(client, auth_header):
    assert _post(client, auth_header(SEED_USERS["doktor"]), patient=999999).status_code == 404


# --------------------------------------------------------------- geçersiz veri
def test_reference_range_low_above_high_is_rejected(client, auth_header):
    r = _post(client, auth_header(SEED_USERS["doktor"]), _lab(ref_range_low=9.0, ref_range_high=4.0))
    assert r.status_code == 422


def test_future_collection_date_is_rejected(client, auth_header):
    r = _post(client, auth_header(SEED_USERS["doktor"]), _lab(collected_at="2099-01-01"))
    assert r.status_code == 422


def test_empty_test_name_is_rejected(client, auth_header):
    r = _post(client, auth_header(SEED_USERS["doktor"]), _lab(test_name=""))
    assert r.status_code == 422


def test_optional_fields_can_be_omitted(client, auth_header):
    body = {"test_name": "Kreatinin", "result_value": 1.1, "unit": "mg/dL",
            "collected_at": "2026-12-02", "source": "Demo Lab"}
    r = _post(client, auth_header(SEED_USERS["doktor"]), body)
    assert r.status_code == 201 and r.json()["ref_range_low"] is None and r.json()["doctor_comment"] is None


# --------------------------------------------------------------- görüntüleme
def test_assigned_doctor_can_list_and_sees_created(client, auth_header):
    _post(client, auth_header(SEED_USERS["doktor"]))
    r = _get(client, auth_header(SEED_USERS["doktor"]))
    assert r.status_code == 200 and any(x["test_name"] == "HbA1c" for x in r.json())


def test_patient_can_list(client, auth_header):
    assert _get(client, auth_header(SEED_USERS["hasta"])).status_code == 200


def test_caregiver_without_lab_permission_cannot_list(client, auth_header):
    # Seed'de bakıcının can_view_labs = 0
    assert _get(client, auth_header(SEED_USERS["bakici"])).status_code == 403


def test_caregiver_with_lab_permission_can_list(client, db, auth_header):
    db.execute(text("UPDATE PatientAssignments SET can_view_labs=1 "
                    "WHERE patient_id=:p AND assignee_user_id=4 AND assignment_type='CAREGIVER'"),
               {"p": PATIENT})
    assert _get(client, auth_header(SEED_USERS["bakici"])).status_code == 200


def test_unassigned_doctor_cannot_list(client, auth_header):
    assert _get(client, auth_header(UNASSIGNED_DOCTOR)).status_code == 403


def test_admin_cannot_list(client, auth_header):
    assert _get(client, auth_header(SEED_USERS["yonetici"])).status_code == 403


def test_list_without_token_is_401(client):
    assert client.get(f"/api/patients/{PATIENT}/labs").status_code == 401
