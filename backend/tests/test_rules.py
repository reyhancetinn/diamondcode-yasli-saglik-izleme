"""Kural yönetimi testleri (DC-D1).

Kapsanan müşteri kararları (Toplantı 1, karar 9-10):
- Yeni kural DRAFT açılır; DRAFT -> CLINICALLY_VALIDATED -> ACTIVE sırası atlanamaz.
- Klinik onayda kaynak bilgisi zorunlu; onaylayan doktor kaydedilir.
- Yalnızca doktor kural yönetir; hasta, bakıcı ve yönetici 403 alır.
- Hastaya özel kuralı yalnızca o hastaya atanmış doktor yönetir.
- Kural değişiklikleri AuditLogs'a yazılır (BR-31).
"""
import pytest
from sqlalchemy import text

from app.services.rule_engine import evaluate_reading
from tests.conftest import SEED_USERS

PATIENT = 1  # seed: hasta@demo.local, doktor@demo.local'e atanmış

GLUCOSE_RULE = {
    "name": "TEST - Kan şekeri çok yüksek",
    "reading_type": "GLUCOSE",
    "rule_kind": "THRESHOLD",
    "condition_params": {"operator": ">=", "value": 300},
    "severity": "URGENT",
}


@pytest.fixture
def doctor(auth_header):
    return auth_header(SEED_USERS["doktor"])


def create(client, headers, **overrides):
    return client.post("/api/rules", json={**GLUCOSE_RULE, **overrides}, headers=headers)


def make_unassigned_doctor(db) -> tuple[int, str]:
    """Hiçbir hastaya atanmamış ikinci doktor (seed'de henüz yok)."""
    uid = db.execute(
        text("INSERT INTO Users (role_id, email, password_hash, full_name, is_active) "
             "SELECT role_id, 'doktor2@test.local', 'x', 'Atanmamış Doktor', 1 FROM Roles WHERE role_name = 'DOKTOR'")
    ).lastrowid
    return (uid, "DOKTOR")


def audit_count(db, action: str, rule_id: int | None = None) -> int:
    sql = "SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"
    params = {"a": action}
    if rule_id is not None:
        sql += " AND entity_type = 'AlertRules' AND entity_id = :id"
        params["id"] = rule_id
    return db.execute(text(sql), params).scalar()


# ================================================================ oluşturma
def test_doctor_creates_rule_as_draft(client, db, doctor):
    r = create(client, doctor)
    assert r.status_code == 201, r.text
    rule = r.json()
    assert rule["approval_status"] == "DRAFT"
    assert rule["version"] == 1
    assert rule["created_by_user_id"] == SEED_USERS["doktor"][0]
    assert rule["approved_by_user_id"] is None
    assert rule["condition_params"] == {"operator": ">=", "value": 300}
    assert audit_count(db, "RULE_CREATED", rule["rule_id"]) == 1


def test_trend_rule_can_be_created(client, doctor):
    r = create(client, doctor, name="TEST - Kan şekeri artış trendi", rule_kind="TREND",
               condition_params={"n": 3, "direction": "increasing"}, severity="INFO")
    assert r.status_code == 201, r.text
    assert r.json()["rule_kind"] == "TREND"


@pytest.mark.parametrize("who", ["hasta", "bakici", "yonetici"])
def test_only_doctor_can_create_rule(client, db, auth_header, who):
    before = audit_count(db, "ACCESS_DENIED")
    r = create(client, auth_header(SEED_USERS[who]))
    assert r.status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 1


def test_unauthenticated_request_is_rejected(client):
    assert client.get("/api/rules").status_code == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"condition_params": {"operator": "=>", "value": 250}},          # geçersiz operatör
        {"condition_params": {"operator": ">=", "value": "çok"}},        # sayı değil
        {"condition_params": {"operator": ">="}},                        # değer yok
        {"rule_kind": "TREND", "condition_params": {"n": 1, "direction": "increasing"}},
        {"rule_kind": "TREND", "condition_params": {"n": 3, "direction": "yukarı"}},
        {"rule_kind": "TREND", "condition_params": {"n": 50, "direction": "increasing"}},
        {"rule_kind": "MISSING_DATA"},                                   # MVP dışı tür
        {"severity": "KRITIK"},
        {"reading_type": "KOLESTEROL"},
        {"name": "  "},
        {"condition_params": {"operator": ">=", "value": 90, "field": "diastolic"}},  # BP dışı
    ],
)
def test_invalid_rule_data_is_rejected(client, doctor, overrides):
    assert create(client, doctor, **overrides).status_code == 422


def test_duplicate_rule_name_is_rejected(client, doctor):
    assert create(client, doctor).status_code == 201
    assert create(client, doctor).status_code == 409


def test_patient_specific_rule_by_assigned_doctor(client, doctor):
    r = create(client, doctor, patient_id=PATIENT)
    assert r.status_code == 201, r.text
    assert r.json()["patient_id"] == PATIENT


def test_unassigned_doctor_cannot_create_patient_rule(client, db, auth_header):
    other = auth_header(make_unassigned_doctor(db))
    before = audit_count(db, "ACCESS_DENIED")
    r = create(client, other, patient_id=PATIENT)
    assert r.status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 1


def test_patient_rule_for_missing_patient_is_404(client, doctor):
    assert create(client, doctor, patient_id=999999).status_code == 404


# ================================================================ onay akışı
def test_full_lifecycle_draft_validated_active_retired(client, db, doctor):
    rule_id = create(client, doctor).json()["rule_id"]

    r = client.post(f"/api/rules/{rule_id}/validate", json={"source_reference": "Test kuralı - klinik değildir"},
                    headers=doctor)
    assert r.status_code == 200, r.text
    assert r.json()["approval_status"] == "CLINICALLY_VALIDATED"
    assert r.json()["approved_by_user_id"] == SEED_USERS["doktor"][0]   # kendi kuralını onaylayabilir
    assert r.json()["source_reference"] == "Test kuralı - klinik değildir"
    assert r.json()["approved_at"] is not None

    r = client.post(f"/api/rules/{rule_id}/activate", headers=doctor)
    assert r.status_code == 200, r.text
    assert r.json()["approval_status"] == "ACTIVE"

    r = client.post(f"/api/rules/{rule_id}/retire", headers=doctor)
    assert r.status_code == 200, r.text
    assert r.json()["approval_status"] == "RETIRED"

    for action in ("RULE_CREATED", "RULE_VALIDATED", "RULE_ACTIVATED", "RULE_RETIRED"):
        assert audit_count(db, action, rule_id) == 1, action


def test_validate_without_source_is_rejected(client, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    assert client.post(f"/api/rules/{rule_id}/validate", json={}, headers=doctor).status_code == 422
    assert client.post(f"/api/rules/{rule_id}/validate", json={"source_reference": "   "},
                       headers=doctor).status_code == 422


def test_draft_cannot_be_activated_directly(client, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    r = client.post(f"/api/rules/{rule_id}/activate", headers=doctor)
    assert r.status_code == 409
    rules = client.get("/api/rules", params={"approval_status": "DRAFT"}, headers=doctor).json()
    assert rule_id in [x["rule_id"] for x in rules]


def test_rule_cannot_be_validated_twice(client, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    body = {"source_reference": "Test"}
    assert client.post(f"/api/rules/{rule_id}/validate", json=body, headers=doctor).status_code == 200
    assert client.post(f"/api/rules/{rule_id}/validate", json=body, headers=doctor).status_code == 409


def test_retired_rule_cannot_be_reactivated(client, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    client.post(f"/api/rules/{rule_id}/retire", headers=doctor)
    assert client.post(f"/api/rules/{rule_id}/activate", headers=doctor).status_code == 409
    assert client.post(f"/api/rules/{rule_id}/retire", headers=doctor).status_code == 409


def test_unknown_rule_is_404(client, doctor):
    assert client.post("/api/rules/999999/activate", headers=doctor).status_code == 404


@pytest.mark.parametrize("who", ["hasta", "bakici", "yonetici"])
def test_only_doctor_can_change_rule_status(client, auth_header, doctor, who):
    rule_id = create(client, doctor).json()["rule_id"]
    other = auth_header(SEED_USERS[who])
    assert client.post(f"/api/rules/{rule_id}/validate", json={"source_reference": "Test"},
                       headers=other).status_code == 403
    # BR-26 / FR-27: yönetici kuralı devre dışı bırakabilir; hasta ve bakıcı bırakamaz.
    expected = 200 if who == "yonetici" else 403
    assert client.post(f"/api/rules/{rule_id}/retire", headers=other).status_code == expected


def test_unassigned_doctor_cannot_manage_patient_rule(client, db, auth_header, doctor):
    rule_id = create(client, doctor, patient_id=PATIENT).json()["rule_id"]
    other = auth_header(make_unassigned_doctor(db))
    r = client.post(f"/api/rules/{rule_id}/validate", json={"source_reference": "Test"}, headers=other)
    assert r.status_code == 403
    # Başka doktorun hastasına özel kural listede de görünmez
    listed = [x["rule_id"] for x in client.get("/api/rules", headers=other).json()]
    assert rule_id not in listed


# ================================================================ listeleme
def test_list_filters_by_status(client, doctor):
    # Seed'deki kurallara güvenmeden kendi DRAFT ve ACTIVE kuralımızı oluştururuz.
    draft_id = create(client, doctor).json()["rule_id"]
    active_id = create(client, doctor, name="TEST - Aktif liste kuralı").json()["rule_id"]
    client.post(f"/api/rules/{active_id}/validate", json={"source_reference": "Test"}, headers=doctor)
    client.post(f"/api/rules/{active_id}/activate", headers=doctor)

    rules = client.get("/api/rules", params={"approval_status": "ACTIVE"}, headers=doctor).json()
    ids = [x["rule_id"] for x in rules]
    assert active_id in ids and draft_id not in ids
    assert all(x["approval_status"] == "ACTIVE" for x in rules)


def test_list_rejects_unknown_status(client, doctor):
    assert client.get("/api/rules", params={"approval_status": "SILINDI"}, headers=doctor).status_code == 422


# ================================================================ kural motoruyla birlikte
def test_only_activated_rule_produces_alert(client, db, doctor):
    """Demo akışı: doktor kuralı onaylayıp aktifleştirmeden ölçüm uyarı üretmez."""
    rule_id = create(client, doctor, patient_id=PATIENT,
                     condition_params={"operator": ">=", "value": 200}, severity="WARNING").json()["rule_id"]

    def add_reading(value):
        # Her ölçüm farklı zamanda (aynı zaman damgası mükerrer sayılır, FR-18)
        rid = db.execute(
            text("INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, unit, "
                 "measured_at, source) VALUES (:p, 3, 'GLUCOSE', :v, 'mg/dL', "
                 "UTC_TIMESTAMP() - INTERVAL (300 - :v) MINUTE, 'MANUAL')"),
            {"p": PATIENT, "v": value},
        ).lastrowid
        return evaluate_reading(db, rid)

    def alerts():
        return db.execute(text("SELECT COUNT(*) FROM Alerts WHERE rule_id = :r"), {"r": rule_id}).scalar()

    add_reading(210)
    assert alerts() == 0                     # DRAFT: uyarı yok

    client.post(f"/api/rules/{rule_id}/validate", json={"source_reference": "Test"}, headers=doctor)
    add_reading(211)
    assert alerts() == 0                     # onaylı ama aktif değil: uyarı yok

    client.post(f"/api/rules/{rule_id}/activate", headers=doctor)
    add_reading(212)
    assert alerts() == 1                     # ACTIVE: uyarı oluştu
