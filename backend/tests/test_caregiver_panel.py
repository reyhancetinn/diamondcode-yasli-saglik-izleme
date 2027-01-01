"""Bakıcı kartları, TC-154–157. Test verileri her testin sonunda geri alınır."""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

URL = "/api/caregiver/patients?panel=true"


def _cards(client, auth_header):
    response = client.get(URL, headers=auth_header(SEED_USERS["bakici"]))
    assert response.status_code == 200, response.text
    return response.json()


def _alert(db, patient=1, severity="WARNING", status="NOTIFIED"):
    db.execute(text("""
        INSERT INTO Alerts (patient_id, rule_id, rule_version, severity, status, message,
                            window_start, window_end, last_occurrence_at, reviewed_by_user_id)
        VALUES (:patient, 1, 1, :severity, :status, 'Panel testi', UTC_TIMESTAMP(),
                UTC_TIMESTAMP(), UTC_TIMESTAMP(), :reviewer)
    """), dict(patient=patient, severity=severity, status=status,
               reviewer=2 if status in ("RESOLVED", "UNDER_REVIEW") else None))


def test_panel_counts_by_patient(client, db, auth_header):
    """TC-154: kapatılanlar sayılmaz, incelemedekiler açık kalır."""
    db.execute(text("UPDATE Users SET is_active=1 WHERE user_id=6"))
    db.execute(text("""
        INSERT INTO PatientAssignments (patient_id, assignee_user_id, granted_by_user_id,
            assignment_type, can_receive_alerts, start_date)
        VALUES (2, 4, 6, 'CAREGIVER', 1, UTC_DATE())
    """))
    _alert(db, severity="URGENT")
    _alert(db, status="UNDER_REVIEW")
    _alert(db, severity="URGENT", status="RESOLVED")
    _alert(db, patient=2)
    cards = {c["patient_id"]: c["summary"] for c in _cards(client, auth_header)}
    assert (cards[1]["open_count"], cards[1]["urgent_count"]) == (2, 1)
    assert (cards[2]["open_count"], cards[2]["urgent_count"]) == (1, 0)
    assert cards[2]["doctors"] == []
    assert db.execute(text("SELECT COUNT(*) FROM AlertSeen")).scalar() == 0


def test_panel_doctors(client, db, auth_header):
    """TC-155: yalnızca aktif doktorlar, bir hasta için tek kart."""
    summary = _cards(client, auth_header)[0]["summary"]
    assert summary["open_count"] == 0
    assert summary["doctors"] == [{"name": "Dr. Demo Hekim", "specialty": "Dahiliye"}]
    db.execute(text("""
        INSERT INTO PatientAssignments (patient_id, assignee_user_id, granted_by_user_id,
            assignment_type, start_date) VALUES (1, 5, 1, 'DOCTOR', UTC_DATE())
    """))
    _alert(db)
    cards = _cards(client, auth_header)
    assert len(cards) == 1 and cards[0]["summary"]["open_count"] == 1
    assert len(cards[0]["summary"]["doctors"]) == 2
    db.execute(text("UPDATE Users SET is_active=0 WHERE user_id=5"))
    db.execute(text("UPDATE PatientAssignments SET status='ENDED' WHERE assignment_id=1"))
    assert _cards(client, auth_header)[0]["summary"]["doctors"] == []


def test_panel_contact(client, db, auth_header):
    """TC-156: telefon yalnızca açık uyarı varsa gelir, uyarı içeriği dönmez."""
    db.execute(text("UPDATE Users SET phone='05000000000' WHERE user_id=3"))
    assert "patient_phone" not in _cards(client, auth_header)[0]["summary"]
    _alert(db, severity="URGENT")
    summary = _cards(client, auth_header)[0]["summary"]
    assert summary["patient_phone"] == "05000000000"
    assert set(summary) == {"open_count", "urgent_count", "doctors", "patient_phone"}


def test_panel_permissions(client, db, auth_header):
    """TC-157: uyarı izni yoksa özet, atama biterse kart dönmez."""
    _alert(db)
    db.execute(text("UPDATE PatientAssignments SET can_receive_alerts=0 WHERE assignment_id=2"))
    assert "summary" not in _cards(client, auth_header)[0]
    db.execute(text("UPDATE PatientAssignments SET status='ENDED' WHERE assignment_id=2"))
    assert _cards(client, auth_header) == []
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("role", ["hasta", "doktor", "yonetici"])
def test_panel_requires_caregiver(client, auth_header, role):
    assert client.get(URL, headers=auth_header(SEED_USERS[role])).status_code == 403
