from fastapi import APIRouter

from app.db.session import check_database

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    """Servis ayakta mı ve veritabanına bağlanabiliyor mu?"""
    return {
        "status": "ok",
        "database": "ok" if check_database() else "unreachable",
    }
