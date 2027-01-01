"""TC-151–153. Vite açıkken proje kökünde çalıştırın.
python -m pip install pytest playwright
python -m playwright install chromium
python -m pytest -q frontend/tests/test_caregiver_packages.py
Tarayıcıdaki API yanıtları örnektir. Gerçek hesaplara dokunulmaz.
"""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def browser_page():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173")
        page.add_init_script("localStorage.setItem('dc_token', 'test')")
        page.set_default_timeout(5000)
        yield page
        browser.close()


def test_permission_packages(browser_page):
    """TC-151: yeni bakıcıda tüm izinler kapalı, paket değişimi önceki seçimi temizler."""
    page = browser_page
    writes = []

    def respond(route):
        path = route.request.url.split("/api/")[1].split("?")[0]
        if route.request.method == "POST":
            writes.append(route.request.post_data_json)
            data = {}
        elif path == "auth/me":
            data = {"role": "HASTA", "full_name": "Test Hasta"}
        elif path == "caregivers/search":
            data = {"user_id": 15, "full_name": "Test Yakını", "email": "test@example.org"}
        else:
            data = []
        route.fulfill(json=data)

    page.route("**/api/**", respond)
    page.goto("/bakicilarim")
    page.get_by_label("Bakıcının kayıtlı e-posta adresi").fill("test@example.org")
    page.get_by_role("button", name="Ara", exact=True).click()
    package = page.get_by_label("İzin paketi")
    expect(package).to_have_value("none")
    expect(page.get_by_role("checkbox")).to_have_count(4)
    expect(page.locator("input:checked")).to_have_count(0)
    expect(page.get_by_text("EKG", exact=False)).to_have_count(0)
    for label, checked in [
        ("Tam bakım", [True, True, True, True]),
        ("Sadece takip", [True, False, True, False]),
        ("Ölçüm desteği", [True, False, True, True]),
    ]:
        package.select_option(label=label)
        assert [box.is_checked() for box in page.get_by_role("checkbox").all()] == checked
    assert not writes
    page.get_by_role("button", name="İzin ver").click()
    expect(page.get_by_role("status")).to_contain_text("izinler verildi")
    assert writes == [dict(caregiver_user_id=15, can_view_readings=True, can_view_labs=False,
                           can_receive_alerts=True, can_enter_readings=True)]


def test_no_ecg_in_panel(browser_page):
    """TC-152: eski API yanıtı bile EKG satırını geri getirmemeli."""
    page = browser_page

    def respond(route):
        if route.request.url.endswith("/auth/me"):
            route.fulfill(json={"role": "BAKICI", "full_name": "Test Yakını"})
        else:
            route.fulfill(json=[dict(patient_id=1, patient_name="Test Hasta",
                                     assignment_id=2, can_view_ecg=True)])

    page.route("**/api/**", respond)
    page.goto("/panel")
    expect(page.locator("article li")).to_have_count(4)
    expect(page.locator("article")).not_to_contain_text("EKG")


def test_custom_and_revoke(browser_page):
    """TC-153: mevcut izinleri özelleştir, kaydet, geri al."""
    page = browser_page
    row = dict(assignment_id=2, caregiver_name="Test Yakını", status="ACTIVE",
               start_date="2026-12-01", can_view_readings=True, can_receive_alerts=True,
               can_view_labs=False, can_enter_readings=False)
    writes = []

    def respond(route):
        path = route.request.url.split("/api/")[1]
        if path == "auth/me":
            data = {"role": "HASTA", "full_name": "Test Hasta"}
        elif path == "patients/me/caregivers":
            data = [row]
        elif path == "caregiverassignments/2" and route.request.method == "PATCH":
            writes.append(route.request.post_data_json)
            row.update(writes[-1])
            data = row
        elif path == "caregiverassignments/2/revoke" and route.request.method == "POST":
            row.update(status="ENDED", end_date="2027-01-01")
            data = row
        else:
            data = []
        route.fulfill(json=data)

    page.route("**/api/**", respond)
    page.goto("/bakicilarim")
    package = page.get_by_label("İzin paketi")
    expect(package).to_have_value("follow")
    package.select_option(label="Tam bakım")
    page.get_by_label("Uyarıları alabilsin").uncheck()
    expect(package).to_have_value("custom")
    assert not writes
    page.get_by_role("button", name="Değişiklikleri kaydet").click()
    expect(page.get_by_role("status")).to_contain_text("güncellendi")
    assert writes == [dict(can_view_readings=True, can_view_labs=True,
                           can_receive_alerts=False, can_enter_readings=True)]
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="İzni geri al").click()
    expect(page.get_by_role("heading", name="Geri alınan izinler")).to_be_visible()
    expect(package).to_have_count(0)
