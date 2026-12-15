"""Veritabanı bağlantısı.

Tablolar `db/schema.sql` ile oluşturulur (tek doğru kaynak, bkz. DC-02).
Uygulama tabloları kendisi yaratmaz; yalnızca bağlanır.
"""
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# BR-05: tüm zamanlar UTC saklanır. Her bağlantının saat dilimi UTC'ye ayarlanır;
# böylece CURRENT_TIMESTAMP / NOW() bilgisayarın yerel saatinden (ör. Türkiye, +03:00)
# bağımsız olarak UTC yazar. Kullanıcıya gösterirken Europe/Istanbul'a çevrilir.
#
# Bağlantı havuzu (NFR-15): FastAPI senkron uç noktaları en fazla 40 iş parçacığında
# paralel çalışır. Havuz bundan küçük olursa (SQLAlchemy varsayılanı 5 + 10) yoğun
# yükte istekler bağlantı bekleyip 30 sn sonra hata verir. Yük testinde (100 eş zamanlı
# kullanıcı) görülen bu durum için havuz 20 + 30 = 50 bağlantıya çıkarıldı
# (MySQL varsayılan üst sınırı 151).
engine = create_engine(
    settings.database_url,
    pool_size=20,
    max_overflow=30,
    pool_timeout=10,
    pool_pre_ping=True,
    pool_recycle=3600,
    connect_args={"init_command": "SET time_zone = '+00:00'"},
)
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
