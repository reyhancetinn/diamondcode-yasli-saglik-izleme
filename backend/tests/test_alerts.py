"""Uyarı durumları testleri (DC-13; Proje 3: B3, D3, D5).

Kapsanan müşteri kararları ve kabul ölçütleri:
- Sıra NOTIFIED -> ACKNOWLEDGED -> UNDER_REVIEW -> RESOLVED; aşama atlanamaz.
- "Gördü" bilgisi kişiye göre tutulur ve ekranda açılınca otomatik kaydedilir (düğme yok);
  hasta/bakıcı görse de uyarı doktorun listesinde "işlem bekliyor" kalır (hoca geri bildirimi).
- "Kendimi kötü hissediyorum": uyarı ACİL olur, doktorun listesinde en üste çıkar.
- Aranacak numaralar rolüne göre gösterilir (hasta telefonu, acil durum kişisi).
- Doktor için tek akış: "Ele al" -> aksiyon + not -> "Kapat". Ele almak için
  başkasının "Gördüm" demesi gerekmez.
- Ele alma / kapatma yalnızca atanmış doktor; bakıcı 403 alır. Kapatırken aksiyon ve not zorunlu.
- Her geçişte kim / ne zaman kaydedilir (Alerts alanları + AlertSeen + AuditLogs).
- Menü rozeti için özet sayılar (D5).
- Yönetici uyarı göremez (BR-27).
"""
import pytest
from sqlalchemy import text

from app.services.rule_engine import evaluate_reading
from tests.conftest import SEED_USERS

PATIENT = 1
DOCTOR2 = (5, "DOKTOR")  # seed: hiçbir hastaya atanmamış ikinci doktor
CLOSE = {"resolution_action": "PATIENT_CALLED", "review_note": "Hasta arandı, değer kontrol edildi."}


@pytest.fixture
def alert_id(db):
    """Hasta 1 için sistemin NOTIFIED yaptığı örnek bir uyarı (seed kural 1)."""
    return db.execute(
        text(
            """
            INSERT INTO Alerts (patient_id, rule_id, rule_version, severity, status, message,
                                window_start, window_end, last_occurrence_at, notification_status, notified_at)
            VALUES (1, 1, 1, 'WARNING', 'NOTIFIED', 'TEST uyarısı', UTC_TIMESTAMP(), UTC_TIMESTAMP(),
                    UTC_TIMESTAMP(), 'SENT', UTC_TIMESTAMP())
            """
        )
    ).lastrowid


@pytest.fixture
def h(auth_header):
    return {who: auth_header(SEED_USERS[who]) for who in SEED_USERS} | {"doktor2": auth_header(DOCTOR2)}


def post(client, headers, alert_id, action, **body):
    return client.post(f"/api/alerts/{alert_id}/{action}", headers=headers, json=body or None)


def get_alert(client, headers, alert_id, **params):
    return next(a for a in client.get("/api/alerts", headers=headers, params=params).json()
                if a["alert_id"] == alert_id)


def audit_count(db, action, alert_id=None):
    sql = "SELECT COUNT(*) FROM AuditLogs WHERE action_type = :a"
    params = {"a": action}
    if alert_id is not None:
        sql += " AND entity_type = 'Alerts' AND entity_id = :id"
        params["id"] = alert_id
    return db.execute(text(sql), params).scalar()


def status_of(db, alert_id):
    return db.execute(text("SELECT status FROM Alerts WHERE alert_id = :id"), {"id": alert_id}).scalar()


# ================================================================ listeleme
@pytest.mark.parametrize("who", ["hasta", "bakici", "doktor"])
def test_related_users_see_the_alert(client, h, alert_id, who):
    alert = get_alert(client, h[who], alert_id)
    assert alert["status"] == "NOTIFIED"
    assert alert["patient_name"] == "Demo Hasta"
    assert alert["waiting_doctor"] is True
    assert alert["seen_by_me"] is False


def test_buttons_depend_on_role(client, h, alert_id):
    """Hasta/bakıcı "Gördüm" görür; atanmış doktor doğrudan "Ele al" görür."""
    for who in ("hasta", "bakici"):
        a = get_alert(client, h[who], alert_id)
        assert (a["can_acknowledge"], a["can_take"], a["can_resolve"]) == (True, False, False), who
    a = get_alert(client, h["doktor"], alert_id)
    assert (a["can_acknowledge"], a["can_take"], a["can_resolve"]) == (False, True, False)


def test_rule_name_shown_only_to_doctor(client, h, alert_id):
    assert get_alert(client, h["doktor"], alert_id)["rule_name"]
    assert get_alert(client, h["hasta"], alert_id)["rule_name"] is None
    assert get_alert(client, h["bakici"], alert_id)["rule_name"] is None


def test_unassigned_doctor_does_not_see_alert(client, h, alert_id):
    ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["doktor2"]).json()]
    assert alert_id not in ids


def test_caregiver_without_alert_permission_does_not_see_alert(client, db, h, alert_id):
    db.execute(text("UPDATE PatientAssignments SET can_receive_alerts = 0 WHERE assignment_id = 2"))
    ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["bakici"]).json()]
    assert alert_id not in ids
    assert post(client, h["bakici"], alert_id, "acknowledge").status_code == 403


def test_admin_cannot_see_alerts(client, db, h, alert_id):
    before = audit_count(db, "ACCESS_DENIED")
    assert client.get("/api/alerts", headers=h["yonetici"]).status_code == 403
    assert client.get("/api/alerts/summary", headers=h["yonetici"]).status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 2


def test_unauthenticated_request_is_rejected(client):
    assert client.get("/api/alerts").status_code == 401
    assert client.get("/api/alerts/summary").status_code == 401


def test_resolved_alerts_hidden_by_default(client, h, alert_id):
    post(client, h["doktor"], alert_id, "take")
    post(client, h["doktor"], alert_id, "resolve", **CLOSE)
    open_ids = [a["alert_id"] for a in client.get("/api/alerts", headers=h["doktor"]).json()]
    closed_ids = [a["alert_id"] for a in client.get("/api/alerts", params={"status": "RESOLVED"},
                                                      headers=h["doktor"]).json()]
    assert alert_id not in open_ids and alert_id in closed_ids


def test_list_filters_by_patient(client, h, alert_id):
    ids = [a["alert_id"] for a in client.get("/api/alerts", params={"patient_id": PATIENT},
                                              headers=h["doktor"]).json()]
    assert alert_id in ids
    assert client.get("/api/alerts", params={"patient_id": 9999}, headers=h["doktor"]).json() == []


def test_list_rejects_unknown_status(client, h):
    assert client.get("/api/alerts", params={"status": "SILINDI"}, headers=h["doktor"]).status_code == 422


# ================================================================ kişiye göre "Gördüm" (B3)
def test_patient_seen_does_not_change_status_for_doctor(client, db, h, alert_id):
    """Hasta "Gördüm" dese de uyarı doktor için "işlem bekliyor" kalır."""
    r = post(client, h["hasta"], alert_id, "acknowledge")
    assert r.status_code == 200, r.text
    assert r.json()["seen_by_me"] is True
    assert r.json()["status"] == "NOTIFIED"
    assert status_of(db, alert_id) == "NOTIFIED"

    doc = get_alert(client, h["doktor"], alert_id)
    assert doc["waiting_doctor"] is True and doc["can_take"] is True
    assert [s["role"] for s in doc["seen_by"]] == ["HASTA"]
    # Bakıcı için de hâlâ görülmedi
    assert get_alert(client, h["bakici"], alert_id)["seen_by_me"] is False


def test_each_person_acknowledges_once(client, db, h, alert_id):
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 200
    assert post(client, h["bakici"], alert_id, "acknowledge").status_code == 200
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 409
    roles = [s["role"] for s in get_alert(client, h["doktor"], alert_id)["seen_by"]]
    assert sorted(roles) == ["BAKICI", "HASTA"]
    assert audit_count(db, "ALERT_SEEN", alert_id) == 2


def test_doctor_seen_moves_to_acknowledged(client, db, h, alert_id):
    r = post(client, h["doktor"], alert_id, "acknowledge")
    assert r.status_code == 200
    assert r.json()["status"] == "ACKNOWLEDGED"
    assert r.json()["acknowledged_by_user_id"] == SEED_USERS["doktor"][0]
    assert r.json()["can_take"] is True


def test_caregiver_can_still_acknowledge_while_doctor_reviews(client, h, alert_id):
    post(client, h["doktor"], alert_id, "take")
    a = get_alert(client, h["bakici"], alert_id)
    assert a["status"] == "UNDER_REVIEW" and a["waiting_doctor"] is False and a["can_acknowledge"] is True
    assert post(client, h["bakici"], alert_id, "acknowledge").status_code == 200


def test_new_alert_cannot_be_acknowledged(client, db, h, alert_id):
    """NEW durumunu yalnızca sistem NOTIFIED yapar."""
    db.execute(text("UPDATE Alerts SET status = 'NEW' WHERE alert_id = :id"), {"id": alert_id})
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 409


def test_resolved_alert_cannot_be_acknowledged(client, h, alert_id):
    post(client, h["doktor"], alert_id, "take")
    post(client, h["doktor"], alert_id, "resolve", **CLOSE)
    assert post(client, h["hasta"], alert_id, "acknowledge").status_code == 409


# ================================================================ otomatik "gördü" kaydı
def test_opening_alerts_records_seen_automatically(client, db, h, alert_id):
    r = client.post("/api/alerts/seen", json={"alert_ids": [alert_id]}, headers=h["hasta"])
    assert r.status_code == 200 and r.json()["recorded"] == 1
    # İkinci kez açmak yeni kayıt oluşturmaz; durum değişmez
    assert client.post("/api/alerts/seen", json={"alert_ids": [alert_id]}, headers=h["hasta"]).json()["recorded"] == 0
    assert status_of(db, alert_id) == "NOTIFIED"
    assert get_alert(client, h["hasta"], alert_id)["seen_by_me"] is True
    assert [s["role"] for s in get_alert(client, h["doktor"], alert_id)["seen_by"]] == ["HASTA"]


def test_seen_ignores_alerts_user_cannot_see(client, db, h, alert_id):
    r = client.post("/api/alerts/seen", json={"alert_ids": [alert_id, 999999]}, headers=h["doktor2"])
    assert r.status_code == 200 and r.json()["recorded"] == 0
    assert get_alert(client, h["doktor"], alert_id)["seen_by"] == []


def test_seen_requires_ids(client, h):
    assert client.post("/api/alerts/seen", json={"alert_ids": []}, headers=h["hasta"]).status_code == 422


# ================================================================ "Kendimi kötü hissediyorum"
@pytest.mark.parametrize("who", ["hasta", "bakici"])
def test_unwell_report_makes_alert_urgent(client, db, h, alert_id, who):
    a = get_alert(client, h[who], alert_id)
    assert a["can_report_unwell"] is True and a["unwell_reported_at"] is None
    r = post(client, h[who], alert_id, "unwell")
    assert r.status_code == 200, r.text
    assert r.json()["severity"] == "URGENT" and r.json()["unwell_reported_at"] is not None
    assert status_of(db, alert_id) == "NOTIFIED"  # hâlâ doktoru bekliyor
    doc = get_alert(client, h["doktor"], alert_id)
    assert doc["severity"] == "URGENT" and doc["unwell_reported_at"] is not None
    assert client.get("/api/alerts/summary", headers=h["doktor"]).json()["urgent"] >= 1
    assert audit_count(db, "ALERT_PATIENT_UNWELL", alert_id) == 1


def test_doctor_and_admin_cannot_report_unwell(client, h, alert_id):
    assert get_alert(client, h["doktor"], alert_id)["can_report_unwell"] is False
    assert post(client, h["doktor"], alert_id, "unwell").status_code == 403
    assert post(client, h["yonetici"], alert_id, "unwell").status_code == 403


def test_unwell_on_resolved_alert_is_rejected(client, h, alert_id):
    post(client, h["doktor"], alert_id, "take")
    post(client, h["doktor"], alert_id, "resolve", **CLOSE)
    assert post(client, h["hasta"], alert_id, "unwell").status_code == 409


def test_phone_numbers_by_role(client, db, h, alert_id):
    db.execute(text("UPDATE Users SET phone = '05551112233' WHERE user_id = 3"))
    db.execute(text("UPDATE Patients SET emergency_contact_name = 'Kızı Ayşe', "
                    "emergency_contact_phone = '05559998877' WHERE patient_id = 1"))
    pat, care, doc = (get_alert(client, h[w], alert_id) for w in ("hasta", "bakici", "doktor"))
    assert pat["patient_phone"] is None and pat["emergency_contact_phone"] == "05559998877"
    assert care["patient_phone"] == "05551112233" and care["emergency_contact_name"] == "Kızı Ayşe"
    assert doc["patient_phone"] == "05551112233" and doc["emergency_contact_phone"] is None


# ================================================================ doktor akışı (D3)
def test_doctor_flow_take_and_close(client, db, h, alert_id):
    """Kimse "Gördüm" demeden doktor ele alır; aksiyon + not ile kapatır."""
    r = post(client, h["doktor"], alert_id, "take")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "UNDER_REVIEW"
    assert r.json()["acknowledged_by_user_id"] == SEED_USERS["doktor"][0]
    assert r.json()["reviewed_by_user_id"] == SEED_USERS["doktor"][0]
    assert r.json()["can_resolve"] is True and r.json()["can_take"] is False

    r = post(client, h["doktor"], alert_id, "resolve", **CLOSE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "RESOLVED"
    assert body["resolution_action"] == "PATIENT_CALLED"
    assert body["review_note"] == CLOSE["review_note"]
    assert body["reviewed_at"] is not None

    # Ara adım (ACKNOWLEDGED) da kaydedildi: aşama atlanmadı
    for action in ("ALERT_ACKNOWLEDGED", "ALERT_REVIEW_STARTED", "ALERT_RESOLVED"):
        assert audit_count(db, action, alert_id) == 1, action
    # Denetim kaydına sağlık verisi / not yazılmaz
    details = db.execute(text("SELECT details FROM AuditLogs WHERE entity_type = 'Alerts' AND entity_id = :id"),
                         {"id": alert_id}).scalars().all()
    assert all("Hasta arandı" not in (d or "") for d in details)


def test_take_after_patient_seen(client, h, alert_id):
    post(client, h["hasta"], alert_id, "acknowledge")
    r = post(client, h["doktor"], alert_id, "take")
    assert r.status_code == 200
    assert r.json()["acknowledged_by_user_id"] == SEED_USERS["doktor"][0]


def test_review_is_alias_of_take(client, h, alert_id):
    assert post(client, h["doktor"], alert_id, "review").json()["status"] == "UNDER_REVIEW"


def test_notified_cannot_jump_to_resolved(client, h, alert_id):
    assert post(client, h["doktor"], alert_id, "resolve", **CLOSE).status_code == 409


def test_cannot_take_twice(client, h, alert_id):
    assert post(client, h["doktor"], alert_id, "take").status_code == 200
    assert post(client, h["doktor"], alert_id, "take").status_code == 409


@pytest.mark.parametrize("who", ["hasta", "bakici", "yonetici"])
def test_only_doctor_can_take_and_resolve(client, h, alert_id, who):
    assert post(client, h[who], alert_id, "take").status_code == 403
    post(client, h["doktor"], alert_id, "take")
    assert post(client, h[who], alert_id, "resolve", **CLOSE).status_code == 403


def test_unassigned_doctor_cannot_touch_alert(client, db, h, alert_id):
    before = audit_count(db, "ACCESS_DENIED")
    assert post(client, h["doktor2"], alert_id, "acknowledge").status_code == 403
    assert post(client, h["doktor2"], alert_id, "take").status_code == 403
    assert audit_count(db, "ACCESS_DENIED") == before + 2


@pytest.mark.parametrize("body", [
    None, {}, {"review_note": "Arandı"},
    {"resolution_action": "PATIENT_CALLED"},
    {"resolution_action": "PATIENT_CALLED", "review_note": "  "},
    {"resolution_action": "PATIENT_CALLED", "review_note": "x" * 2001},
    {"resolution_action": "SILINDI", "review_note": "Geçersiz aksiyon"},
    # READING_VOIDED'u yalnızca sistem yazar (ölçüm iptal edilince, CR-12); doktor seçemez
    {"resolution_action": "READING_VOIDED", "review_note": "Elle seçilemez"},
])
def test_resolve_requires_action_and_note(client, h, alert_id, body):
    post(client, h["doktor"], alert_id, "take")
    r = client.post(f"/api/alerts/{alert_id}/resolve", headers=h["doktor"], json=body)
    assert r.status_code == 422


def test_alert_closed_by_voided_reading_is_listed(client, db, h, alert_id):
    """Ölçüm iptal edilince sistemin READING_VOIDED ile kapattığı uyarı listede okunabilir (CR-12).
    Kapatan kişi ölçümü iptal eden kullanıcıdır (chk_al_resolved)."""
    db.execute(text("UPDATE Alerts SET status = 'RESOLVED', reviewed_by_user_id = 3, reviewed_at = UTC_TIMESTAMP(), "
                    "resolution_action = 'READING_VOIDED', review_note = 'Ölçüm iptal edildi' "
                    "WHERE alert_id = :id"), {"id": alert_id})
    rows = client.get("/api/alerts", params={"status": "RESOLVED"}, headers=h["doktor"]).json()
    a = next(x for x in rows if x["alert_id"] == alert_id)
    assert a["resolution_action"] == "READING_VOIDED"


def test_unknown_alert_is_404(client, h):
    assert post(client, h["doktor"], 999999, "acknowledge").status_code == 404
    assert post(client, h["doktor"], 999999, "take").status_code == 404


# ================================================================ rozet (D5)
def test_summary_for_patient_counts_unseen(client, h, alert_id):
    s = client.get("/api/alerts/summary", headers=h["hasta"]).json()
    assert s["open"] >= 1 and s["unseen"] >= 1 and s["badge"] == s["unseen"]
    before = s["unseen"]
    post(client, h["hasta"], alert_id, "acknowledge")
    assert client.get("/api/alerts/summary", headers=h["hasta"]).json()["unseen"] == before - 1


def test_summary_for_doctor_counts_waiting(client, h, alert_id):
    s = client.get("/api/alerts/summary", headers=h["doktor"]).json()
    before = s["needs_action"]
    assert before >= 1 and s["badge"] == before
    # Hastanın "Gördüm"ü doktorun sayısını azaltmaz
    post(client, h["hasta"], alert_id, "acknowledge")
    assert client.get("/api/alerts/summary", headers=h["doktor"]).json()["needs_action"] == before
    # Doktor ele alınca hâlâ kendi işi; kapatınca düşer
    post(client, h["doktor"], alert_id, "take")
    assert client.get("/api/alerts/summary", headers=h["doktor"]).json()["needs_action"] == before
    post(client, h["doktor"], alert_id, "resolve", **CLOSE)
    assert client.get("/api/alerts/summary", headers=h["doktor"]).json()["needs_action"] == before - 1


def test_summary_for_unassigned_doctor_is_empty(client, h, alert_id):
    assert client.get("/api/alerts/summary", headers=h["doktor2"]).json()["badge"] == 0


# ================================================================ kural motoruyla birlikte
def test_demo_flow_from_reading_to_resolved(client, db, h):
    """Demo: kural aktif -> 260 girilir -> uyarı -> bakıcı gördü -> doktor ele aldı -> kapattı."""
    source = {"source_reference": "TEST KURALI - klinik değildir"}
    client.post("/api/rules/1/validate", json=source, headers=h["doktor"])
    client.post("/api/rules/1/activate", headers=h["doktor"])

    reading_id = db.execute(
        text("INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, unit, "
             "measured_at, source) VALUES (1, 3, 'GLUCOSE', 260, 'mg/dL', UTC_TIMESTAMP(), 'MANUAL')")
    ).lastrowid
    [new_alert] = evaluate_reading(db, reading_id)

    alert = get_alert(client, h["bakici"], new_alert)
    assert alert["status"] == "NOTIFIED" and alert["severity"] == "WARNING"

    assert post(client, h["bakici"], new_alert, "acknowledge").status_code == 200
    assert get_alert(client, h["doktor"], new_alert)["waiting_doctor"] is True
    assert post(client, h["doktor"], new_alert, "take").status_code == 200
    r = post(client, h["doktor"], new_alert, "resolve",
             resolution_action="APPOINTMENT_GIVEN", review_note="Hasta arandı, kontrol randevusu verildi.")
    assert r.json()["status"] == "RESOLVED"
