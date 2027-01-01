"""Vite çalışırken: python -m pytest frontend/tests/test_patient_links.py
Gereksinimler: pytest, playwright ve Chromium (playwright install chromium).
Gerçek hesap ve veritabanı kullanılmaz.
"""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def panel():
    patients = [
        dict(patient_id=i, assignment_id=i + 100, patient_name=name, full_name=name,
             can_enter_readings=True, can_view_readings=True, can_view_labs=True)
        for i, name in [(11, "Birinci Hasta"), (42, "İkinci Hasta")]
    ]
    requests = []

    def respond(route):
        path = route.request.url.split("/api/")[1].split("?")[0]
        if path == "auth/me":
            data = {"role": "BAKICI", "full_name": "Test Bakıcı"}
        elif path in ("caregiver/patients", "patients/accessible"):
            data = patients
        else:
            if path.startswith("patients/"):
                requests.append((route.request.method, path))
            data = {"triggered_alerts": []} if route.request.method == "POST" else []
        route.fulfill(json=data)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173")
        page.set_default_timeout(5000)
        page.add_init_script("localStorage.setItem('dc_token', 'test')")
        page.route("**/api/**", respond)
        page.goto("/panel")
        expect(page.locator("article")).to_have_count(2)
        yield page, patients, requests
        browser.close()


def test_reading_link(panel):
    """TC-148"""
    page, _, requests = panel
    page.locator("article").nth(1).get_by_role("link", name="Ölçümler").click()
    expect(page.locator("select").first).to_have_value("42")
    page.get_by_label("Değer", exact=True).fill("105")
    page.get_by_role("button", name="Ölçümü kaydet").click()
    expect(page.get_by_text("Ölçüm kaydedildi.")).to_be_visible()
    assert ("POST", "patients/42/readings") in requests
    assert all(path.startswith("patients/42/") for _, path in requests)


def test_lab_link(panel):
    """TC-149"""
    page, _, requests = panel
    with page.expect_request("**/api/patients/*/labs") as req:
        page.locator("article").nth(1).get_by_role("link", name="Laboratuvar").click()
    expect(page.locator("select").first).to_have_value("42")
    assert req.value.url.endswith("/patients/42/labs")
    assert all(path == "patients/42/labs" for _, path in requests)


@pytest.mark.parametrize("path", ["/olcumler", "/laboratuvar"])
def test_invalid_link(panel, path):
    """TC-150: izin kaldırılmışsa tek kalan hastaya da geçilmemeli."""
    page, patients, requests = panel
    patients.pop()
    for query in ("hasta=42", "hasta=", "hasta=abc", "hasta=11&hasta=42", "hasta=1.1e1"):
        page.goto(f"{path}?{query}")
        expect(page.get_by_role("alert")).to_contain_text("Bu hastaya")
        expect(page.locator("form, select")).to_have_count(0)
        assert not requests
    # Parametresiz menü girişi hâlâ çalışır.
    with page.expect_request("**/api/patients/11/**"):
        page.goto(path)
