"""Veritabanı bağlantısı.

Tablolar `db/schema.sql` ile oluşturulur (tek doğru kaynak, bkz. DC-02).
Uygulama tabloları kendisi yaratmaz; yalnızca bağlanır.
"""
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=3600)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI bağımlılığı: her istek için bir oturum açar ve sonunda kapatır."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database() -> bool:
    """Veritabanına ulaşılabiliyor mu? (health endpoint için)"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
