"""Proje 3 · İ-6: tahlil girerken önerilen referans aralığı.

Önce hastanın aynı test için önceki sonucundaki aralık, yoksa kaynaklı genel yetişkin aralığı,
o da yoksa öneri yok. Seed: patient 1 = hasta@demo.local (user 3, K).
"""
from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1


def _ref(client, header, test_name, patient=PATIENT):
    return client.get(f"/api/patients/{patient}/labs/reference", headers=header, params={"test_name": test_name})


def test_general_reference_when_no_previous_result(client, auth_header):
    r = _ref(client, auth_header(SEED_USERS["hasta"]), "Kreatinin")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["ref_range_low"], body["ref_range_high"], body["basis"]) == (0.6, 1.2, "general")
    assert "Merck Manual" in body["note"] and "kâğıdınızdaki" in body["note"]


def test_hemoglobin_reference_depends_on_sex(client, auth_header, db):
    h = auth_header(SEED_USERS["hasta"])
    woman = _ref(client, h, "Hemoglobin").json()                      # seed: hasta K
    db.execute(text("UPDATE Patients SET gender = 'E' WHERE patient_id = :p"), {"p": PATIENT})
    man = _ref(client, h, "Hemoglobin").json()
    assert (woman["ref_range_low"], woman["ref_range_high"]) == (12, 16)
    assert (man["ref_range_low"], man["ref_range_high"]) == (13, 18)


def test_previous_result_range_is_preferred(client, auth_header):
    h = auth_header(SEED_USERS["hasta"])
    body = {"test_name": "Kreatinin", "result_value": 0.9, "unit": "mg/dL", "collected_at": "2026-12-20",
            "source": "Örnek Laboratuvarı", "ref_range_low": 0.5, "ref_range_high": 1.1}
    assert client.post(f"/api/patients/{PATIENT}/labs", headers=h, json=body).status_code == 201
    r = _ref(client, h, "Kreatinin").json()
    assert (r["ref_range_low"], r["ref_range_high"], r["basis"]) == (0.5, 1.1, "previous")
    assert "20.12.2026" in r["note"] and "Örnek Laboratuvarı" in r["note"]


def test_no_suggestion_when_source_has_no_value(client, auth_header):
    r = _ref(client, auth_header(SEED_USERS["hasta"]), "D vitamini").json()
    assert (r["ref_range_low"], r["ref_range_high"], r["basis"]) == (None, None, "none")


def test_assigned_doctor_gets_suggestion(client, auth_header):
    assert _ref(client, auth_header(SEED_USERS["doktor"]), "TSH").json()["basis"] == "general"


def test_caregiver_and_unassigned_doctor_denied(client, auth_header):
    assert _ref(client, auth_header(SEED_USERS["bakici"]), "TSH").status_code == 403
    assert _ref(client, auth_header((5, "DOKTOR")), "TSH").status_code == 403


def test_unsupported_test_rejected(client, auth_header):
    assert _ref(client, auth_header(SEED_USERS["hasta"]), "Kan grubu").status_code == 422
