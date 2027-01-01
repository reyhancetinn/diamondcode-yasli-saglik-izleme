"""TC-158–161. Vite 5173 açıkken pytest ve Playwright Chromium ile çalıştırılır."""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


def alert(i, severity="WARNING", status="NOTIFIED"):
    return dict(alert_id=i, patient_id=1, severity=severity, status=status,
                message=f"Test bildirimi {i}", generated_at=f"2026-12-0{i}T10:00:00",
                seen_by_me=False, can_acknowledge=True, can_report_unwell=True,
                emergency_contact_phone="0500 000 00 00", unwell_reported_at=None)


@pytest.fixture
def panel():
    data = {
        "auth/me": dict(user_id=3, role="HASTA", full_name="Test Hasta"),
        "patients/accessible": [dict(patient_id=1, full_name="Test Hasta")],
        "patients/1/readings": [],
        "patients/me/doctors": [dict(full_name="Test Hekim", specialty="Dahiliye", institution="Test Hastanesi")],
        "profile": dict(emergency_contact_name="Test Yakın", emergency_contact_phone="0500 000 00 00"),
        "alerts/summary": dict(badge=1, urgent=0),
        "alerts": [alert(1)],
    }
    seen = []

    def respond(route):
        path = route.request.url.split("/api/")[1].split("?")[0]
        if path == "alerts/seen":
            seen.extend(route.request.post_data_json["alert_ids"])
            route.fulfill(json={"recorded": 1})
        elif data.get(path) is None:
            route.fulfill(status=500, json={"detail": "Test hatası"})
        else:
            route.fulfill(json=data[path])

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173")
        page.add_init_script("localStorage.setItem('dc_token','test')")
        page.route("**/api/**", respond)
        yield page, data, seen
        browser.close()


def test_open_alerts(panel):
    page, data, seen = panel
    page.set_viewport_size({"width": 375, "height": 400})
    data["alerts"] = [alert(7, "URGENT", "RESOLVED")] + [alert(i) for i in range(2, 7)] + [alert(1, "URGENT")]
    page.goto("/panel")
    cards = page.locator(".alert-item")
    expect(page.get_by_text("Açık uyarılar (6)")).to_be_visible()
    expect(cards).to_have_count(5)
    expect(cards.first).to_contain_text("Test bildirimi 1")
    expect(cards.last).to_contain_text("Test bildirimi 3")
    expect(page.get_by_text("Gördüm", exact=True)).to_have_count(0)
    with page.expect_response("**/alerts/seen"):
        cards.first.get_by_text("Test bildirimi 1").evaluate("(el) => el.scrollIntoView({block: 'center'})")
    assert seen == [1]
    data["alerts"] = [alert(7, "URGENT", "RESOLVED")]
    page.reload()
    expect(page.get_by_text("Açık uyarınız yok.")).to_be_visible()


def test_patient_unwell(panel):
    page, data, _ = panel
    data["alerts/1/unwell"] = dict(alert(1, "URGENT"), unwell_reported_at="2026-12-01T11:00:00",
                                    seen_by_me=True, can_acknowledge=False)
    page.goto("/panel")
    card = page.locator(".alert-item")
    expect(card.get_by_text("Tekrar ölç")).to_have_attribute("href", "/olcumler?hasta=1")
    button = card.get_by_text("Kendimi kötü hissediyorum")
    with page.expect_request("**/alerts/1/unwell") as req:
        button.click()
    assert req.value.method == "POST"
    expect(card.locator('a[href="tel:112"]')).to_have_count(1)
    expect(card.get_by_text("Yakınımı ara")).to_have_attribute("href", "tel:05000000000")
    expect(button).to_have_count(0)
    expect(card.get_by_text("Tekrar ölç")).to_have_count(0)


def test_patient_contacts(panel):
    page, data, _ = panel
    page.goto("/panel")
    expect(page.get_by_text("Test Hekim")).to_be_visible()
    expect(page.get_by_text("Dahiliye · Test Hastanesi")).to_be_visible()
    contact = page.get_by_role("region", name="Acil durum kişim")
    expect(contact.get_by_text("Test Yakın")).to_be_visible()
    expect(contact.locator('a[href="tel:05000000000"]')).to_have_count(1)
    expect(contact.get_by_text("Düzenle")).to_have_attribute("href", "/profil")
    data["patients/me/doctors"] = []
    data["profile"] = {}
    page.reload()
    expect(page.get_by_text("Henüz atanmış bir doktorunuz yok.")).to_be_visible()
    expect(contact.get_by_text("Kişi ekle")).to_have_attribute("href", "/profil")
    data["profile"] = {"emergency_contact_phone": "123abc"}
    page.reload()
    expect(contact.get_by_text("Profilinize geçerli bir telefon numarası ekleyin.")).to_be_visible()
    expect(contact.locator('a[href^="tel:"]')).to_have_count(0)


def test_panel_errors(panel):
    page, data, _ = panel
    data["alerts"] = None
    data["patients/1/readings"] = None
    page.goto("/panel")
    expect(page.get_by_text("Uyarılar yüklenemedi.")).to_be_visible()
    expect(page.get_by_text("Açık uyarınız yok.")).to_have_count(0)
    expect(page.get_by_text("Test Hekim")).to_be_visible()
    data["alerts"] = [alert(1)]
    page.reload()
    page.get_by_text("Kendimi kötü hissediyorum").click()
    expect(page.get_by_text("Bildirim doğrulanamadı.", exact=False)).to_be_visible()
    expect(page.get_by_text("Tekrar ölç")).to_be_visible()
