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

    # Kimlik doğrulama (JWT) - DC-03'te kullanılacak
    JWT_SECRET: str = "degistir"
    JWT_EXPIRES_MIN: int = 30

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        )


settings = Settings()
