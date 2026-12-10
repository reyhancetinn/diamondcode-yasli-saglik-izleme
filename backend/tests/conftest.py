"""Ortak test ayarları (DC-04).

Veritabanı gerektiren testler, geliştirme veritabanına (db/schema.sql + db/seed.sql
yüklenmiş `diamondcode`) bağlanır. Her test kendi işlem (transaction) içinde
çalışır ve sonunda GERİ ALINIR: testler veritabanında kalıcı değişiklik bırakmaz.

MySQL çalışmıyorsa veritabanı testleri otomatik olarak atlanır (skip).

Kullanım:
    def test_ornek(client, auth_header):
        r = client.get("/api/...", headers=auth_header(SEED_USERS["hasta"]))
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.session import check_database, engine, get_db
from app.main import app

# db/seed.sql'deki demo kullanıcılar: (user_id, rol)
SEED_USERS = {
    "yonetici": (1, "YONETICI"),
    "doktor": (2, "DOKTOR"),
    "hasta": (3, "HASTA"),
    "bakici": (4, "BAKICI"),
}


@pytest.fixture
def db():
    """Testin sonunda geri alınan bir veritabanı oturumu.

    Kod içinde `db.commit()` çağrılsa bile değişiklikler savepoint'te kalır ve
    test bitince dış işlemle birlikte geri alınır.
    """
    if not check_database():
        pytest.skip("MySQL'e ulaşılamıyor; veritabanı testleri atlandı.")
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def client(db):
    """Uygulamanın `get_db` bağımlılığını test oturumuyla değiştiren TestClient."""
    app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def auth_header():
    """`auth_header(SEED_USERS["doktor"])` -> {"Authorization": "Bearer ..."}"""

    def make(user: tuple[int, str]) -> dict:
        user_id, role = user
        return {"Authorization": f"Bearer {create_access_token(user_id, role)}"}

    return make
