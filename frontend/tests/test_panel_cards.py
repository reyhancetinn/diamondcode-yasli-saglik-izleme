"""TC-154–157. Vite açıkken proje kökünde python -m pytest frontend/tests/test_panel_cards.py
Gereksinimler: pytest, playwright, Chromium. Arama bağlantılarına tıklanmaz.
"""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def panel():
    summary = dict(open_count=2, urgent_count=1, patient_phone="0500 000 00 00",
                   doctors=[dict(name="Demo Hekim", specialty="Dahiliye")])
    cards = [
        dict(assignment_id=10, patient_id=11, patient_name="Birinci Hasta",
             can_receive_alerts=True, can_enter_readings=True, summary=summary),
        dict(assignment_id=20, patient_id=42, patient_name="İkinci Hasta",
             can_receive_alerts=True, can_view_labs=True,
             summary=dict(open_count=0, urgent_count=0, doctors=[])),
        # Yanlış bir API yanıtı gelse de izinsiz kartta özet gösterilmemeli.
        dict(assignment_id=30, patient_id=51, patient_name="Üçüncü Hasta",
             can_receive_alerts=False, summary=summary),
    ]
    requests = []

    def respond(route):
        path = route.request.url.split("/api/")[1]
        requests.append(path)
        if path == "auth/me":
            data = {"role": "BAKICI", "full_name": "Test Yakını"}
        elif path == "caregiver/patients?panel=true":
            data = cards
        elif path == "alerts/summary":
            data = {"badge": 0, "urgent": 0}
        else:
            data = []
        route.fulfill(json=data)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173")
        page.add_init_script("localStorage.setItem('dc_token', 'test')")
        page.set_default_timeout(5000)
        page.route("**/api/**", respond)
        page.goto("/panel")
        expect(page.locator("article")).to_have_count(3)
        yield page, cards, requests
        browser.close()


def test_alert_navigation(panel):
    page, _, requests = panel
    first, second, _ = page.locator("article").all()
    expect(first).to_contain_text("2 açık uyarı")
    expect(first).to_contain_text("1 acil")
    expect(second).to_contain_text("Açık uyarı yok")
    assert "alerts/seen" not in requests
    with page.expect_request("**/api/alerts?patient_id=11"):
        first.get_by_role("link", name="Uyarıları gör").click()
    assert page.url.endswith("/uyarilar?hasta=11")


def test_card_contact_and_privacy(panel):
    page, _, _ = panel
    first, second, third = page.locator("article").all()
    expect(first).to_contain_text("Demo Hekim · Dahiliye")
    expect(second).to_contain_text("Aktif doktor ataması yok.")
    expect(first.locator('a[href="tel:112"]')).to_have_count(1)
    expect(first.get_by_text("Hastayı ara")).to_have_attribute("href", "tel:05000000000")
    expect(second.get_by_text("Hastayı ara")).to_have_count(0)
    expect(third).not_to_contain_text("Demo Hekim")
    expect(third.locator('a:not([href="tel:112"])')).to_have_count(0)
    expect(third).not_to_contain_text("açık uyarı")


def test_panel_refresh(panel):
    page, cards, _ = panel
    first = page.locator("article").first
    cards[0]["summary"]["patient_phone"] = None
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(first).to_contain_text("telefon numarası yok")
    expect(first.get_by_text("Hastayı ara")).to_have_count(0)
    cards[0]["can_receive_alerts"] = False
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(first).not_to_contain_text("Demo Hekim")
    expect(first.get_by_text("Uyarıları gör")).to_have_count(0)
