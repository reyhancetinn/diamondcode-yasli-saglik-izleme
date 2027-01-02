"""TC-162–164. Vite 5173 açıkken pytest, Playwright ve Chromium ile çalışır.
Yönetici ekranı sahte API yanıtlarıyla sınanır. Gerçek atama yapılmaz.
"""
import os

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def admin():
    options = {
        "patients": [dict(patient_id=i, full_name=f"Hasta {i}", email=f"h{i}@example.org")
                     for i in (1, 2, 3)],
        "doctors": [dict(doctor_user_id=9, full_name="Doktor A")],
    }
    rows = [
        dict(assignment_id=i, patient_id=i, doctor_user_id=d, status=s,
             patient_name=f"Hasta {i}", doctor_name="Test", start_date="2026-12-01")
        for i, d, s in [(1, 9, "ACTIVE"), (2, 9, "ENDED"), (3, 8, "ACTIVE")]
    ]
    posts = []
    data = {
        "auth/me": dict(role="YONETICI", full_name="Test Yönetici", user_id=5),
        "admin/dashboard": dict(users_by_role={}, total_active_users=5, pending_accounts=0,
                                failed_logins_24h=0, recent_failed_logins=[],
                                backup=dict(last_backup_at=None, note="Test")),
        "admin/assignments/options": options,
    }

    def respond(route):
        req = route.request
        path = req.url.split("/api/")[1]
        if path.startswith("admin/assignments?"):
            result = [r for r in rows if r["status"] == "ACTIVE" or "only_active=false" in path]
        elif path == "admin/assignments" and req.method == "POST":
            posts.append(req.post_data_json)
            result = dict(**posts[-1], assignment_id=4, patient_name="Hasta 2",
                          doctor_name="Doktor A", status="ACTIVE", start_date="2027-01-01")
            rows.append(result)
        elif path in data:
            result = data[path]
        else:
            return route.fulfill(status=404, json={})
        if result is None:
            return route.fulfill(status=500, json={"detail": "Test hatası"})
        route.fulfill(json=result)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(base_url="http://127.0.0.1:5173")
        page.add_init_script("localStorage.setItem('dc_token', 'test')")
        page.route("**/api/**", respond)
        yield page, options, posts, data
        browser.close()


def test_unassigned_card(admin):
    page, _, posts, _ = admin
    page.goto("/panel")
    card = page.get_by_role("region", name="Doktoru olmayan hastalar")
    expect(card.locator("strong")).to_have_text("2")
    card.get_by_text("İsimleri göster").click()
    expect(card.locator("li")).to_have_text(["Hasta 2", "Hasta 3"])
    expect(card).not_to_contain_text("@")
    assert not posts


def test_filtered_assignment(admin):
    page, _, posts, _ = admin
    page.goto("/panel")
    page.get_by_role("link", name="Doktor ata →").click()
    patient = page.locator("#as-patient")
    expect(patient.locator("option")).to_have_count(3)
    expect(patient).to_have_value("")
    expect(patient.locator('option[value="1"]')).to_have_count(0)
    page.get_by_label("Sonlanan atamaları da göster").check()
    expect(page.locator("tbody tr")).to_have_count(3)
    patient.select_option("2")
    page.locator("#as-doctor").select_option("9")
    assert posts == []
    page.get_by_role("button", name="Doktoru ata").click()
    expect(page.get_by_role("status")).to_contain_text("Hasta 2")
    expect(patient.locator("option")).to_have_count(2)
    assert posts == [{"patient_id": 2, "doctor_user_id": 9}]
    page.get_by_label("Yalnızca doktoru olmayan hastaları göster").uncheck()
    expect(patient.locator("option")).to_have_count(4)
    expect(patient).to_have_value("")


def test_unassigned_retry(admin):
    page, options, _, data = admin
    data["admin/assignments/options"] = None
    page.goto("/panel")
    expect(page.get_by_text("Atama bilgileri yüklenemedi.")).to_be_visible()
    expect(page.get_by_text("Aktif kullanıcı", exact=True)).to_be_visible()
    expect(page.get_by_text("Atama bekleyen hasta yok.")).to_have_count(0)
    data["admin/assignments/options"] = dict(options, patients=options["patients"][:1])
    page.get_by_text("Tekrar dene").click()
    expect(page.get_by_text("Atama bekleyen hasta yok.")).to_be_visible()
    expect(page.get_by_role("link", name="Doktor ata →")).to_have_count(0)
