"""TC-131–TC-134 · Proje 3 İ-5: hasta panelinden hızlı ölçüm girişi.

Vite 5173 açıkken pytest ve Playwright Chromium ile çalıştırılır (API sahte yanıtlarla taklit edilir):
    CHROMIUM_PATH=/yol/chrome pytest frontend/tests/test_quick_entry.py
"""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


def created(rtype, value, alerts=(), secondary=None, unit="mg/dL", bmi=None):
    return dict(reading_id=99, patient_id=1, reading_type=rtype, value_primary=value,
                value_secondary=secondary, unit=unit, measured_at="2027-01-02T08:00:00",
                status="ACTIVE", bmi=bmi, triggered_alerts=list(alerts))


@pytest.fixture
def panel():
    data = {
        "auth/me": dict(user_id=3, role="HASTA", full_name="Test Hasta"),
        "patients/accessible": [dict(patient_id=1, full_name="Test Hasta", birth_date="1950-01-01",
                                     can_view_readings=True, can_enter_readings=True,
                                     can_view_labs=True, can_void=True)],
        "patients/1/readings": [],
        "patients/me/doctors": [],
        "profile": dict(emergency_contact_name=None, emergency_contact_phone=None),
        "alerts/summary": dict(badge=0, urgent=0),
        "alerts": [],
    }
    posts = []          # gönderilen ölçümler (gövde)
    replies = []        # sırayla dönülecek POST yanıtları: (durum, gövde)

    def respond(route):
        path = route.request.url.split("/api/")[1].split("?")[0]
        if route.request.method == "POST" and path == "patients/1/readings":
            posts.append(route.request.post_data_json)
            status, body = replies.pop(0)
            route.fulfill(status=status, json=body)
        elif data.get(path) is None:
            route.fulfill(status=500, json={"detail": "Test hatası"})
        else:
            route.fulfill(json=data[path])

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173", viewport={"width": 375, "height": 900})
        page.add_init_script("localStorage.setItem('dc_token','test')")
        page.route("**/api/**", respond)
        page.goto("/panel")
        yield page, posts, replies, data   # data: sahte API yanıtları (test değiştirebilir)
        browser.close()


def test_glucose_saved_without_alert(panel):
    """TC-131: karta dokun → değer → Kaydet; tarih gönderilmez, açlık bilgisi gider, "uyarı oluşmadı" yazar."""
    page, posts, replies, _ = panel
    qe = page.locator(".quick-entry")
    expect(qe.get_by_role("heading", name="Kan şekeri gir")).to_be_visible()
    replies.append((201, created("GLUCOSE", 110)))
    qe.get_by_label("Kan şekeri (mg/dL)").fill("110")
    qe.get_by_role("button", name="Aç karnına").click()
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("✓ Kaydedildi")).to_be_visible()
    expect(qe.get_by_text("Bu ölçüm için uyarı oluşmadı.")).to_be_visible()
    assert posts == [{"reading_type": "GLUCOSE", "unit": "mg/dL", "value_primary": 110, "context_tag": "aclik"}]
    expect(qe.get_by_label("Kan şekeri (mg/dL)")).to_have_value("")
    assert page.evaluate("document.documentElement.scrollWidth") <= 375


def test_alert_result_and_urgent_advice(panel):
    """TC-132: uyarı oluşursa önem ve backend mesajı gösterilir; acilde 112 önerisi çıkar."""
    page, posts, replies, _ = panel
    qe = page.locator(".quick-entry")
    replies.append((201, created("GLUCOSE", 260, alerts=[dict(
        alert_id=5, severity="WARNING", status="NOTIFIED",
        message="Kan şekeriniz yüksek ölçüldü (260 mg/dL). Doktorunuz bilgilendirildi.")])))
    qe.get_by_label("Kan şekeri (mg/dL)").fill("260")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("⚠ Sınırın dışında")).to_be_visible()
    expect(qe.get_by_text("Doktorunuz bilgilendirildi.")).to_be_visible()
    expect(qe.get_by_text("112")).to_have_count(0)

    replies.append((201, created("GLUCOSE", 420, alerts=[dict(
        alert_id=6, severity="URGENT", status="NOTIFIED", message="Kan şekeriniz çok yüksek.")])))
    qe.get_by_label("Kan şekeri (mg/dL)").fill("420")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("⚠ Acil değer")).to_be_visible()
    expect(qe.get_by_text("Kendinizi kötü hissediyorsanız hemen 112'yi arayın.")).to_be_visible()


def test_bp_with_pulse_sends_two_readings(panel):
    """TC-133: tansiyon + nabız tek formdan; büyük ≤ küçük reddedilir; nabız hatası ayrı söylenir."""
    page, posts, replies, _ = panel
    page.locator(".stat-card", has_text="Tansiyon").click()
    qe = page.locator(".quick-entry")
    expect(qe.get_by_role("heading", name="Tansiyon gir")).to_be_visible()

    qe.get_by_label("Büyük tansiyon (mmHg)").fill("80")
    qe.get_by_label("Küçük tansiyon (mmHg)").fill("90")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("Büyük tansiyon, küçük tansiyondan yüksek olmalı.")).to_be_visible()
    assert posts == []

    replies += [(201, created("BP", 130, secondary=85, unit="mmHg")),
                (201, created("HEART_RATE", 72, unit="bpm"))]
    qe.get_by_label("Büyük tansiyon (mmHg)").fill("130")
    qe.get_by_label("Küçük tansiyon (mmHg)").fill("85")
    qe.get_by_label("Nabız (bpm)").fill("72")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("Tansiyon 130 / 85 mmHg · Nabız 72 bpm")).to_be_visible()
    assert [p["reading_type"] for p in posts] == ["BP", "HEART_RATE"]
    assert posts[0]["value_secondary"] == 85 and "measured_at" not in posts[0]

    replies += [(201, created("BP", 128, secondary=84, unit="mmHg")),
                (422, {"detail": "Nabız 20–300 bpm arasında olmalı (girilen: 900)."})]
    qe.get_by_label("Büyük tansiyon (mmHg)").fill("128")
    qe.get_by_label("Küçük tansiyon (mmHg)").fill("84")
    qe.get_by_label("Nabız (bpm)").fill("900")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("Tansiyon kaydedildi ama nabız kaydedilemedi: Nabız 20–300 bpm arasında olmalı (girilen: 900).")).to_be_visible()


def test_decimal_comma_and_errors(panel):
    """TC-134: "36,5" kabul edilir; boş değer ve backend'in aralık hatası Türkçe gösterilir; tür değişince eski sonuç silinir."""
    page, posts, replies, _ = panel
    page.locator(".stat-card", has_text="Vücut ısısı").click()
    qe = page.locator(".quick-entry")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("Vücut ısısı değerini yazın.")).to_be_visible()

    replies.append((201, created("TEMPERATURE", 36.5, unit="°C")))
    qe.get_by_label("Vücut ısısı (°C)").fill("36,5")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_text("Vücut ısısı 36,5 °C")).to_be_visible()
    assert posts[-1]["value_primary"] == 36.5

    replies.append((422, {"detail": "Vücut ısısı 30–45 °C arasında olmalı (girilen: 55)."}))
    qe.get_by_label("Vücut ısısı (°C)").fill("55")
    qe.get_by_role("button", name="Kaydet").click()
    expect(qe.get_by_role("alert")).to_contain_text("Vücut ısısı 30–45 °C arasında olmalı (girilen: 55).")

    page.locator(".stat-card", has_text="Kilo").click()
    expect(qe.get_by_role("heading", name="Kilo gir")).to_be_visible()
    expect(qe.get_by_role("alert")).to_have_count(0)


def test_new_alert_refreshes_panel_and_badge(panel):
    """TC-141 (Nisa'nın #66 incelemesi): uyarı oluşunca paneldeki "Açık uyarılar" ve menü rozeti sayfa yenilenmeden güncellenir."""
    page, posts, replies, data = panel
    expect(page.get_by_text("Açık uyarılar (0)")).to_be_visible()

    new_alert = dict(alert_id=9, patient_id=1, severity="WARNING", status="NOTIFIED",
                     message="Kan şekeriniz yüksek ölçüldü (260 mg/dL).", generated_at="2027-01-02T08:00:00",
                     seen_by_me=False, can_acknowledge=True, can_report_unwell=True,
                     emergency_contact_phone=None, unwell_reported_at=None)
    # Backend artık bu uyarıyı ve rozet sayısını döner
    data.update({"alerts": [new_alert], "alerts/summary": dict(badge=1, urgent=0)})

    replies.append((201, created("GLUCOSE", 260, alerts=[dict(alert_id=9, severity="WARNING", status="NOTIFIED",
                                                               message=new_alert["message"])])))
    qe = page.locator(".quick-entry")
    with page.expect_request("**/api/alerts/summary"):
        qe.get_by_label("Kan şekeri (mg/dL)").fill("260")
        qe.get_by_role("button", name="Kaydet").click()
    expect(page.get_by_text("Açık uyarılar (1)")).to_be_visible()
    expect(page.locator(".alert-item")).to_contain_text("Kan şekeriniz yüksek ölçüldü")
    expect(page.locator(".nav-badge").first).to_have_text("1")
