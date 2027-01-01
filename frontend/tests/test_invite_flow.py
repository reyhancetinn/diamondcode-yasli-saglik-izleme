"""TC-165–167. Vite 5173 + Playwright Chromium, örnek API yanıtları."""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def panel():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = b.new_page(base_url="http://127.0.0.1:5173")
        page.set_default_timeout(4000)
        page.add_init_script("localStorage.setItem('dc_token','test')")
        yield page
        b.close()


def test_code_controls(panel):
    writes = []

    def respond(route):
        path = route.request.url.split("/api/")[1]
        result = []
        if path == "auth/me":
            result = dict(role="HASTA", full_name="Test Hasta")
        elif path == "patients/me/invites" and route.request.method == "POST":
            writes.append(route.request.post_data_json)
            result = dict(id=8, code="012345", expires_at="2027-01-02T08:00:00Z", **writes[0])
        elif path == "patients/me/invites/8/cancel":
            result = {"cancelled": True}
        route.fulfill(json=result)

    panel.route("**/api/**", respond)
    panel.goto("/bakicilarim")
    expect(panel.get_by_text("yönetici tarafından onaylanmış", exact=False)).to_have_count(0)
    panel.get_by_text("Davet kodu oluştur veya yönet").click()
    section = panel.get_by_role("region", name="Bakıcı davetleri")
    expect(section.get_by_role("checkbox")).to_have_count(4)
    expect(section.locator("input:checked")).to_have_count(0)
    section.get_by_label("Laboratuvar sonuçlarımı görebilsin").check()
    section.get_by_text("Kod oluştur", exact=True).click()
    code = section.get_by_text("012345")
    expect(code).to_be_visible()
    assert writes == [dict(can_view_labs=True, can_view_readings=False,
                           can_receive_alerts=False, can_enter_readings=False)]
    section.get_by_text("Kodu gizle").click()
    expect(code).to_have_count(0)
    with panel.expect_request("**/invites/8/cancel"):
        section.get_by_text("Daveti iptal et").click()
    expect(section.get_by_text("Bekleyen davetiniz yok.")).to_be_visible()


def test_code_entry(panel):
    writes = []

    def respond(route):
        path = route.request.url.split("/api/")[1]
        result = []
        if path == "auth/me":
            result = dict(role="BAKICI", full_name="Test Bakıcı")
        elif path == "caregiver/invites/accept":
            writes.append(route.request.post_data_json)
            if len(writes) == 1:
                return route.fulfill(status=404, json={"detail": "Geçersiz kod"})
            result = dict(assignment_id=10)
        elif path.startswith("caregiver/patients") and len(writes) == 2:
            result = [dict(assignment_id=10, patient_id=3, patient_name="Test Hasta", can_view_labs=True)]
        route.fulfill(json=result)

    panel.route("**/api/**", respond)
    panel.goto("/panel")
    panel.get_by_text("Davet kodu gir").click()
    field = panel.get_by_label("Hastanın paylaştığı kod")
    field.fill("geçersiz")
    panel.get_by_text("Daveti kabul et").click()
    expect(panel.get_by_text("Lütfen 6 haneli davet kodunu girin.")).to_be_visible()
    assert writes == []
    field.fill("999999")
    panel.get_by_text("Daveti kabul et").click()
    expect(panel.get_by_text("Geçersiz kod")).to_be_visible()
    field.fill("012345")
    panel.get_by_text("Daveti kabul et").click()
    expect(panel.get_by_text("Davet kabul edildi.")).to_be_visible()
    expect(panel.locator("article")).to_contain_text("Test Hasta")
    expect(field).to_have_value("")
    assert writes[-1] == {"code": "012345"}
