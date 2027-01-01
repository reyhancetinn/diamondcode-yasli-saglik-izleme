"""TC-160 — Hasta panelinde yalnızca oturum sahibinin aktif doktorları."""
import pytest
from sqlalchemy import text

from tests.conftest import SEED_USERS

URL = "/api/patients/me/doctors"


def test_my_doctors(client, db, auth_header):
    headers = auth_header(SEED_USERS["hasta"])
    db.execute(text("""
        INSERT INTO PatientAssignments
            (patient_id, assignee_user_id, granted_by_user_id, assignment_type, start_date)
        VALUES (2, 5, 1, 'DOCTOR', CURRENT_DATE)
    """))
    response = client.get(URL + "?patient_id=2", headers=headers)
    assert response.status_code == 200
    assert response.json() == [
        {"full_name": "Dr. Demo Hekim", "specialty": "Dahiliye", "institution": "Demo Hastanesi"}
    ]
    db.execute(text("UPDATE Users SET is_active=0 WHERE user_id=2"))
    assert client.get(URL, headers=headers).json() == []
    db.execute(text("UPDATE Users SET is_active=1 WHERE user_id=2"))
    db.execute(text("""
        UPDATE PatientAssignments SET status='ENDED', end_date=start_date WHERE assignment_id=1
    """))
    assert client.get(URL, headers=headers).json() == []


@pytest.mark.parametrize("role", ["doktor", "bakici", "yonetici"])
def test_my_doctors_access(client, auth_header, role):
    assert client.get(URL, headers=auth_header(SEED_USERS[role])).status_code == 403
    assert client.get(URL).status_code == 401
