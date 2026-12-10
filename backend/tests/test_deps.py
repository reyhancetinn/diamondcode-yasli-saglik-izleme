"""DC-04: get_current_user ve require_role testleri (veritabanı gerekir).

Testler için ana uygulamaya, yalnızca testte var olan iki uç nokta eklenir.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import CurrentUser, Role, get_current_user, require_role
from app.core.security import create_access_token
from app.main import app
from tests.conftest import SEED_USERS

_router = APIRouter()


@_router.get("/_test/me")
def _me(user: CurrentUser = Depends(get_current_user)):
    return {"user_id": user.user_id, "role": user.role}


@_router.get("/_test/doctor-only")
def _doctor_only(user: CurrentUser = Depends(require_role(Role.DOKTOR))):
    return {"ok": True}


app.include_router(_router, prefix="/api")


def test_no_token_returns_401(client):
    assert client.get("/api/_test/me").status_code == 401


def test_invalid_token_returns_401(client):
    r = client.get("/api/_test/me", headers={"Authorization": "Bearer bozuk.token.degeri"})
    assert r.status_code == 401


def test_expired_token_returns_401(client):
    token = create_access_token(3, "HASTA", expires_minutes=-1)
    r = client.get("/api/_test/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert "süresi" in r.json()["detail"]


def test_valid_token_returns_user_with_role_from_db(client, auth_header):
    r = client.get("/api/_test/me", headers=auth_header(SEED_USERS["hasta"]))
    assert r.status_code == 200
    assert r.json() == {"user_id": 3, "role": "HASTA"}


def test_role_in_token_is_not_trusted(client):
    # Hasta (id 3) token'ında rolü YONETICI yazsa bile veritabanındaki rol geçerlidir.
    token = create_access_token(3, "YONETICI")
    r = client.get("/api/_test/me", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["role"] == "HASTA"


def test_inactive_user_returns_401(client, db, auth_header):
    db.execute(text("UPDATE Users SET is_active = 0 WHERE user_id = 3"))
    r = client.get("/api/_test/me", headers=auth_header(SEED_USERS["hasta"]))
    assert r.status_code == 401


def test_unknown_user_returns_401(client, auth_header):
    r = client.get("/api/_test/me", headers=auth_header((99999, "HASTA")))
    assert r.status_code == 401


def test_allowed_role_passes(client, auth_header):
    r = client.get("/api/_test/doctor-only", headers=auth_header(SEED_USERS["doktor"]))
    assert r.status_code == 200


def test_wrong_role_returns_403_and_is_audited(client, db, auth_header):
    before = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ACCESS_DENIED' AND user_id = 4")
    ).scalar()
    r = client.get("/api/_test/doctor-only", headers=auth_header(SEED_USERS["bakici"]))
    assert r.status_code == 403
    after = db.execute(
        text("SELECT COUNT(*) FROM AuditLogs WHERE action_type = 'ACCESS_DENIED' AND user_id = 4")
    ).scalar()
    assert after == before + 1
