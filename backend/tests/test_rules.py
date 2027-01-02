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
    # Proje 3 (CR-10): doktor yalnızca atandığı hastaya özel kural yazar; genel kurallar sistem eşiğidir.
    "patient_id": PATIENT,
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


# ================================================================ Proje 3 (CR-10, D7, D8)
def audit(db, action):
    return db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"), {"a": action}).scalar()


def test_system_threshold_is_active_after_install(client, doctor):
    """Kurulumdan sonra uyarı çalışsın diye seed'deki sistem eşiği aktif gelir."""
    rules = client.get("/api/rules", params={"approval_status": "ACTIVE"}, headers=doctor).json()
    system = [r for r in rules if r["is_system"]]
    assert [r["rule_id"] for r in system] == [1] and system[0]["patient_id"] is None


def test_doctor_cannot_create_general_rule(client, db, doctor):
    before = audit(db, "ACCESS_DENIED")
    r = create(client, doctor, patient_id=None)
    assert r.status_code == 403 and "sistem eşikleridir" in r.json()["detail"]
    assert audit(db, "ACCESS_DENIED") == before + 1


@pytest.mark.parametrize("action, body", [
    ("validate", {"source_reference": "Test kaynak"}),
    ("activate", None),
    ("retire", None),
    ("publish", {"source_reference": "Test kaynak"}),
    ("versions", {"condition_params": {"operator": ">=", "value": 200}, "severity": "WARNING"}),
])
def test_doctor_cannot_change_system_rule(client, db, doctor, action, body):
    r = client.post(f"/api/rules/1/{action}", json=body, headers=doctor)
    assert r.status_code == 403, r.text
    assert db.execute(text("SELECT approval_status FROM AlertRules WHERE rule_id = 1")).scalar() == "ACTIVE"


def test_publish_in_one_step_keeps_lifecycle_records(client, db, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    r = client.post(f"/api/rules/{rule_id}/publish", json={"source_reference": "Hekim kararı, 01.01.2027"},
                    headers=doctor)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["approval_status"] == "ACTIVE" and out["approved_by_user_id"] == SEED_USERS["doktor"][0]
    assert out["source_reference"] == "Hekim kararı, 01.01.2027" and out["is_system"] is False
    assert audit(db, "RULE_VALIDATED") == 1 and audit(db, "RULE_ACTIVATED") == 1
    assert client.post(f"/api/rules/{rule_id}/publish", json={"source_reference": "tekrar"},
                       headers=doctor).status_code == 409


def test_publish_needs_source(client, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    assert client.post(f"/api/rules/{rule_id}/publish", json={"source_reference": " "},
                       headers=doctor).status_code == 422


def test_create_and_publish_in_same_request(client, db, doctor):
    r = create(client, doctor, name="TEST - Tek adımda yayın", publish_source_reference="Hekim kararı")
    assert r.status_code == 201, r.text
    assert r.json()["approval_status"] == "ACTIVE"
    assert create(client, doctor, name="TEST - Kaynaksız", publish_source_reference="  ").status_code == 422
    assert db.execute(text("SELECT COUNT(*) FROM AlertRules WHERE name = 'TEST - Kaynaksız'")).scalar() == 0


def test_published_patient_rule_triggers_alert_only_for_that_patient(client, db, doctor):
    create(client, doctor, name="TEST - Hastaya özel SpO2", reading_type="SPO2",
           condition_params={"operator": "<", "value": 92}, severity="URGENT", publish_source_reference="Hekim kararı")
    reading_id = db.execute(
        text("INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, unit, "
             "measured_at, source) VALUES (1, 3, 'SPO2', 90, '%', UTC_TIMESTAMP(), 'MANUAL')")
    ).lastrowid
    alerts = evaluate_reading(db, reading_id)
    assert len(alerts) == 1


def test_unassigned_doctor_cannot_publish(client, db, auth_header, doctor):
    rule_id = create(client, doctor).json()["rule_id"]
    other = auth_header(make_unassigned_doctor(db))
    assert client.post(f"/api/rules/{rule_id}/publish", json={"source_reference": "x kaynak"},
                       headers=other).status_code == 403


def test_templates_have_no_threshold_values(client, doctor, auth_header):
    t = client.get("/api/rules/templates", headers=doctor).json()
    assert {x["key"] for x in t} >= {"glucose_high", "bp_high", "spo2_low", "glucose_trend"}
    assert all("value" not in x for x in t)          # eşik değerini doktor girer
    for who in ("hasta", "bakici", "yonetici"):
        assert client.get("/api/rules/templates", headers=auth_header(SEED_USERS[who])).status_code == 403


# ================================================================ Proje 3 (K5): gevşek hasta eşiği uyarısı
from app.api.rules import is_looser  # noqa: E402


@pytest.mark.parametrize("patient, system, expected", [
    ({"operator": ">=", "value": 400}, {"operator": ">=", "value": 250}, True),    # üst sınır daha yüksek
    ({"operator": ">=", "value": 200}, {"operator": ">=", "value": 250}, False),   # daha sıkı
    ({"operator": ">=", "value": 250}, {"operator": ">=", "value": 250}, False),   # aynı
    ({"operator": ">", "value": 250}, {"operator": ">=", "value": 250}, True),     # aynı değer, > daha geç
    ({"operator": "<=", "value": 60}, {"operator": "<=", "value": 70}, True),      # alt sınır daha düşük
    ({"operator": "<=", "value": 80}, {"operator": "<=", "value": 70}, False),
    ({"operator": "<=", "value": 60}, {"operator": ">=", "value": 250}, False),    # farklı yön
    ({"operator": ">=", "value": 180, "field": "secondary"},
     {"operator": ">=", "value": 140}, False),                                     # farklı alan
])
def test_is_looser(patient, system, expected):
    assert is_looser(patient, system) is expected


def test_looser_patient_rule_is_flagged_but_allowed(client, doctor):
    """Doktor hastaya sistem eşiğinden gevşek sınır yazabilir (BR-17, klinik karar); kural işaretlenir."""
    r = create(client, doctor, name="TEST - Gevşek şeker", condition_params={"operator": ">=", "value": 400},
               severity="WARNING", publish_source_reference="Hekim kararı")
    assert r.status_code == 201 and r.json()["approval_status"] == "ACTIVE"
    assert r.json()["loosens_system_rule_id"] == 1
    listed = {x["rule_id"]: x for x in client.get("/api/rules", headers=doctor).json()}
    assert listed[r.json()["rule_id"]]["loosens_system_rule_id"] == 1
    assert listed[1]["loosens_system_rule_id"] is None


def test_stricter_patient_rule_is_not_flagged(client, doctor):
    r = create(client, doctor, name="TEST - Sıkı şeker", condition_params={"operator": ">=", "value": 200},
               severity="WARNING")
    assert r.json()["loosens_system_rule_id"] is None
