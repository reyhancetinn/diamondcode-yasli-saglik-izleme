from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    # Veritabanı kapalıyken de servis ayakta kalmalı (NFR-27 ruhu)
    assert body["database"] in {"ok", "unreachable"}
