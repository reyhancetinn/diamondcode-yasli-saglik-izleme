"""DC-09: ölçüm ekleme, listeleme ve iptal testleri (FR-13–FR-20).

Seed (db/seed.sql) durumu:
- patient 1  = hasta@demo.local (user 3)
- doktor      = user 2, patient 1'e ATANMIŞ (DOCTOR)
- bakici      = user 4, patient 1'e ATANMIŞ (CAREGIVER, can_view+can_enter açık)
- doktor2     = user 5, HİÇBİR hastaya atanmamış
- Seed'deki kurallar DRAFT'tır; uyarı testleri kendi ACTIVE kuralını kurar.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from tests.conftest import SEED_USERS

PATIENT = 1
# Testler sabit bir tarihe bağlı kalmasın: ölçümler iki gün öncesine girilir
# (BR-06: 7 günden eskisi onay ister, 30 günden eskisi reddedilir).
DAY = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
UNASSIGNED_DOCTOR = (5, "DOKTOR")  # doktor2@demo.local — atanmamış


def _glucose(value, unit="mg/dL", measured_at=f"{DAY} 07:30:00"):
    return {"reading_type": "GLUCOSE", "value_primary": value, "unit": unit, "measured_at": measured_at}


def _post(client, headers, body, patient=PATIENT):
    return client.post(f"/api/patients/{patient}/readings", headers=headers, json=body)


# --------------------------------------------------------------- ekleme (yetki)
def test_patient_can_add_own_reading(client, auth_header):
    r = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(120))
    assert r.status_code == 201, r.text
    assert r.json()["unit"] == "mg/dL" and r.json()["value_primary"] == 120.0


def test_assigned_doctor_cannot_add_reading(client, auth_header):
    # BR-26: doktor ölçümleri okur ve gerekçeyle iptal eder ama EKLEYEMEZ (FR-13 aktörleri
    # hasta ve izinli bakıcıdır).
    r = _post(client, auth_header(SEED_USERS["doktor"]), _glucose(130, measured_at=f"{DAY} 09:00:00"))
    assert r.status_code == 403


def test_caregiver_with_permission_can_add(client, auth_header):
    r = _post(client, auth_header(SEED_USERS["bakici"]), _glucose(125, measured_at=f"{DAY} 10:00:00"))
    assert r.status_code == 201, r.text


def test_caregiver_without_permission_cannot_add(client, db, auth_header):
    # Bakıcının ölçüm girme iznini kapat -> 403 (izinsiz bakıcı ekleyemez)
    db.execute(text("UPDATE PatientAssignments SET can_enter_readings=0 "
                    "WHERE patient_id=:p AND assignee_user_id=4 AND assignment_type='CAREGIVER'"),
               {"p": PATIENT})
    r = _post(client, auth_header(SEED_USERS["bakici"]), _glucose(120))
    assert r.status_code == 403


def test_unassigned_doctor_cannot_add(client, auth_header):
    r = _post(client, auth_header(UNASSIGNED_DOCTOR), _glucose(120))
    assert r.status_code == 403


def test_admin_cannot_add_reading(client, auth_header):
    # Yönetici sağlık verisi görmez/giremez (BR-27)
    r = _post(client, auth_header(SEED_USERS["yonetici"]), _glucose(120))
    assert r.status_code == 403


def test_add_without_token_is_401(client):
    assert _post(client, {}, _glucose(120)).status_code == 401


def test_unknown_patient_is_404(client, auth_header):
    assert _post(client, auth_header(SEED_USERS["doktor"]), _glucose(120), patient=999999).status_code == 404


# --------------------------------------------------------------- geçersiz veri
def test_spo2_above_100_is_rejected(client, auth_header):
    body = {"reading_type": "SPO2", "value_primary": 120, "unit": "%", "measured_at": f"{DAY} 11:00:00"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_bp_requires_diastolic(client, auth_header):
    body = {"reading_type": "BP", "value_primary": 130, "unit": "mmHg", "measured_at": f"{DAY} 12:00:00"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_bp_systolic_must_exceed_diastolic(client, auth_header):
    body = {"reading_type": "BP", "value_primary": 80, "value_secondary": 120, "unit": "mmHg",
            "measured_at": f"{DAY} 12:30:00"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_non_bp_rejects_secondary_value(client, auth_header):
    body = {"reading_type": "GLUCOSE", "value_primary": 120, "value_secondary": 80, "unit": "mg/dL",
            "measured_at": f"{DAY} 13:00:00"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_wrong_unit_is_rejected(client, auth_header):
    body = {"reading_type": "SPO2", "value_primary": 98, "unit": "mg/dL", "measured_at": f"{DAY} 13:30:00"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_future_measured_at_is_rejected(client, auth_header):
    # H-03 (#36): gelecek tarihli ölçüm zamanı reddedilmeli
    body = _glucose(120, measured_at="2030-01-01T10:00:00Z")
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 422


def test_now_measured_at_is_accepted(client, auth_header):
    # measured_at verilmeyince "şimdi" kullanılır ve kabul edilir (H-03 gerilemesi olmasın)
    body = {"reading_type": "GLUCOSE", "value_primary": 120, "unit": "mg/dL"}
    assert _post(client, auth_header(SEED_USERS["hasta"]), body).status_code == 201


def test_valid_bp_is_accepted(client, auth_header):
    body = {"reading_type": "BP", "value_primary": 130, "value_secondary": 85, "unit": "mmHg",
            "measured_at": f"{DAY} 14:00:00"}
    r = _post(client, auth_header(SEED_USERS["hasta"]), body)
    assert r.status_code == 201 and r.json()["value_secondary"] == 85.0


# --------------------------------------------------------------- mmol dönüşümü
def test_glucose_mmol_is_converted_to_mgdl(client, db, auth_header):
    # 10 mmol/L × 18,016 = 180,16 mg/dL
    r = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(10, unit="mmol/L", measured_at=f"{DAY} 15:00:00"))
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["unit"] == "mg/dL"
    assert abs(data["value_primary"] - 180.16) < 0.001
    stored = db.execute(text("SELECT value_primary, unit FROM HealthReadings WHERE reading_id=:i"),
                        {"i": data["reading_id"]}).mappings().first()
    assert float(stored["value_primary"]) == 180.16 and stored["unit"] == "mg/dL"


# --------------------------------------------------------------- kural motoru entegrasyonu
def test_reading_triggers_active_threshold_alert(client, db, auth_header):
    # Demo akışı: doktor kuralı aktifleştirir, sonra yüksek ölçüm uyarı üretir.
    db.execute(text(
        """
        INSERT INTO AlertRules (patient_id, created_by_user_id, approved_by_user_id, name, reading_type,
            rule_kind, condition_params, severity, approval_status, source_reference, version, approved_at)
        VALUES (NULL, 2, 2, 'TEST-aktif-kan-sekeri', 'GLUCOSE', 'THRESHOLD',
            JSON_OBJECT('operator','>=','value',250), 'WARNING', 'ACTIVE', 'test', 1, UTC_TIMESTAMP())
        """
    ))
    db.commit()
    r = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(260, measured_at=f"{DAY} 16:00:00"))
    assert r.status_code == 201, r.text
    alerts = r.json()["triggered_alerts"]
    assert len(alerts) == 1 and alerts[0]["severity"] == "WARNING"


def test_normal_reading_triggers_no_alert(client, db, auth_header):
    db.execute(text(
        """
        INSERT INTO AlertRules (patient_id, created_by_user_id, approved_by_user_id, name, reading_type,
            rule_kind, condition_params, severity, approval_status, source_reference, version, approved_at)
        VALUES (NULL, 2, 2, 'TEST-aktif-kan-sekeri-2', 'GLUCOSE', 'THRESHOLD',
            JSON_OBJECT('operator','>=','value',250), 'WARNING', 'ACTIVE', 'test', 1, UTC_TIMESTAMP())
        """
    ))
    db.commit()
    r = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(120, measured_at=f"{DAY} 16:30:00"))
    assert r.status_code == 201 and r.json()["triggered_alerts"] == []


# --------------------------------------------------------------- listeleme
def test_patient_sees_own_readings(client, auth_header):
    r = client.get(f"/api/patients/{PATIENT}/readings?days=3650", headers=auth_header(SEED_USERS["hasta"]))
    assert r.status_code == 200
    assert any(x["reading_type"] == "GLUCOSE" for x in r.json())  # seed'de glukoz ölçümleri var


def test_assigned_doctor_sees_readings(client, auth_header):
    r = client.get(f"/api/patients/{PATIENT}/readings", headers=auth_header(SEED_USERS["doktor"]))
    assert r.status_code == 200


def test_unassigned_doctor_cannot_list(client, auth_header):
    r = client.get(f"/api/patients/{PATIENT}/readings", headers=auth_header(UNASSIGNED_DOCTOR))
    assert r.status_code == 403


def test_caregiver_without_view_cannot_list(client, db, auth_header):
    db.execute(text("UPDATE PatientAssignments SET can_view_readings=0 "
                    "WHERE patient_id=:p AND assignee_user_id=4 AND assignment_type='CAREGIVER'"),
               {"p": PATIENT})
    r = client.get(f"/api/patients/{PATIENT}/readings", headers=auth_header(SEED_USERS["bakici"]))
    assert r.status_code == 403


# --------------------------------------------------------------- iptal
def test_patient_can_void_with_reason(client, db, auth_header):
    created = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(140, measured_at=f"{DAY} 17:00:00")).json()
    rid = created["reading_id"]
    r = client.post(f"/api/readings/{rid}/void", headers=auth_header(SEED_USERS["hasta"]),
                    json={"reason": "yanlış girildi"})
    assert r.status_code == 200 and r.json()["status"] == "VOIDED"
    logged = db.execute(text("SELECT COUNT(*) FROM AuditLogs WHERE action_type='READING_VOID' AND entity_id=:i"),
                        {"i": rid}).scalar()
    assert logged == 1


def test_void_without_reason_is_rejected(client, auth_header):
    created = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(141, measured_at=f"{DAY} 17:30:00")).json()
    rid = created["reading_id"]
    assert client.post(f"/api/readings/{rid}/void", headers=auth_header(SEED_USERS["hasta"]),
                       json={"reason": ""}).status_code == 422
    assert client.post(f"/api/readings/{rid}/void", headers=auth_header(SEED_USERS["hasta"]),
                       json={}).status_code == 422


def test_caregiver_cannot_void(client, auth_header):
    created = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(142, measured_at=f"{DAY} 18:00:00")).json()
    rid = created["reading_id"]
    r = client.post(f"/api/readings/{rid}/void", headers=auth_header(SEED_USERS["bakici"]),
                    json={"reason": "deneme"})
    assert r.status_code == 403


def test_assigned_doctor_can_void(client, auth_header):
    created = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(143, measured_at=f"{DAY} 18:30:00")).json()
    rid = created["reading_id"]
    r = client.post(f"/api/readings/{rid}/void", headers=auth_header(SEED_USERS["doktor"]),
                    json={"reason": "cihaz hatası"})
    assert r.status_code == 200 and r.json()["status"] == "VOIDED"


def test_double_void_is_conflict(client, auth_header):
    created = _post(client, auth_header(SEED_USERS["hasta"]), _glucose(144, measured_at=f"{DAY} 19:00:00")).json()
    rid = created["reading_id"]
    h = auth_header(SEED_USERS["hasta"])
    assert client.post(f"/api/readings/{rid}/void", headers=h, json={"reason": "a"}).status_code == 200
    assert client.post(f"/api/readings/{rid}/void", headers=h, json={"reason": "b"}).status_code == 409


def test_void_unknown_reading_is_404(client, auth_header):
    r = client.post("/api/readings/999999/void", headers=auth_header(SEED_USERS["hasta"]), json={"reason": "x"})
    assert r.status_code == 404


# --------------------------------------------------------------- Proje 3 · İ-5 hızlı giriş
def test_quick_entry_without_time_is_saved_as_now(client, auth_header, db):
    # Panelden hızlı girişte tarih gönderilmez; backend "şimdi"yi (UTC) yazar.
    before = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    r = _post(client, auth_header(SEED_USERS["hasta"]),
              {"reading_type": "GLUCOSE", "value_primary": 118, "unit": "mg/dL", "context_tag": "aclik"})
    assert r.status_code == 201, r.text
    saved = datetime.fromisoformat(r.json()["measured_at"]).replace(tzinfo=None)
    assert before - timedelta(seconds=1) <= saved <= datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1)
    tag = db.execute(text("SELECT context_tag FROM HealthReadings WHERE reading_id = :i"),
                     {"i": r.json()["reading_id"]}).scalar()
    assert tag == "aclik"


def test_bp_and_pulse_from_same_device_are_two_readings(client, auth_header):
    # Tansiyon aletinin gösterdiği nabız, aynı anda ayrı bir nabız ölçümü olarak kaydedilir.
    h = auth_header(SEED_USERS["hasta"])
    bp = _post(client, h, {"reading_type": "BP", "value_primary": 130, "value_secondary": 85, "unit": "mmHg"})
    hr = _post(client, h, {"reading_type": "HEART_RATE", "value_primary": 72, "unit": "bpm"})
    assert bp.status_code == 201 and hr.status_code == 201, (bp.text, hr.text)


def test_out_of_range_message_is_turkish(client, auth_header):
    # Proje 3: hata mesajında İngilizce kod (TEMPERATURE) değil Türkçe ad ve okunur sayı görünür.
    h = auth_header(SEED_USERS["hasta"])
    r = _post(client, h, {"reading_type": "TEMPERATURE", "value_primary": 55, "unit": "°C"})
    assert r.status_code == 422
    msg = r.json()["detail"]
    assert "TEMPERATURE" not in msg
    assert "Vücut ısısı 30–45 °C arasında olmalı (girilen: 55)" in msg

    r = _post(client, h, {"reading_type": "BP", "value_primary": 140, "value_secondary": 20.5, "unit": "mmHg"})
    assert r.status_code == 422
    assert "Küçük tansiyon 30–200 mmHg arasında olmalı (girilen: 20,5)" in r.json()["detail"]
