"""Uygulama ayarları.

Değerler proje kökündeki `.env` dosyasından okunur (bkz. `.env.example`).
`.env` dosyası repoya eklenmez.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> proje kökü
ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Veritabanı (MySQL 8)
    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_NAME: str = "diamondcode"
    DB_USER: str = "diamondcode_app"
    DB_PASSWORD: str = ""

    # Uygulama
    APP_ENV: str = "development"
    FRONTEND_ORIGIN: str = "http://localhost:5173"

    # Kimlik doğrulama (JWT)
    JWT_SECRET: str = "degistir"
    # FR-05 hareketsizlik zaman aşımı: hasta/bakıcı 30 dk, doktor/yönetici 15 dk.
    # Her başarılı istekte süre yeniden başlar (kayan oturum).
    JWT_EXPIRES_MIN: int = 30          # hasta ve bakıcı
    JWT_EXPIRES_MIN_STAFF: int = 15    # doktor ve yönetici
    PASSWORD_RESET_MIN: int = 30       # FR-04: sıfırlama bağlantısı geçerlilik süresi
    # CR-09 "Beni hatırla": yalnızca hasta ve bakıcı (yakın) için; kullanıldıkça uzar.
    REMEMBER_ME_DAYS: int = 30

    # NFR-03: hassas alanların uygulama düzeyinde şifrelenmesi (AES-256-GCM).
    # 32 baytlık anahtarın base64 hali. Boşsa JWT_SECRET'tan türetilir (yalnızca geliştirme).
    DATA_ENCRYPTION_KEY: str = ""

    def session_minutes(self, role: str) -> int:
        """Role göre hareketsizlik süresi (FR-05)."""
        return self.JWT_EXPIRES_MIN_STAFF if role in ("DOKTOR", "YONETICI") else self.JWT_EXPIRES_MIN

    @staticmethod
    def can_remember(role: str) -> bool:
        """CR-09: "Beni hatırla" yalnızca hasta ve bakıcıya açık; doktor/yönetici kısa oturumda kalır."""
        return role in ("HASTA", "BAKICI")

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        )


settings = Settings()
