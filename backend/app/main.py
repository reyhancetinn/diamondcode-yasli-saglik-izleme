"""Akıllı Yaşlı Sağlığı İzleme ve Erken Uyarı Sistemi - API giriş noktası.

Çalıştırma (backend klasöründen):
    uvicorn app.main:app --reload
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin_dashboard, admin_users, alerts, assignments, auth, caregivers, doctor_dashboard, doctor_requests, health, labs, patients, profile, readings, rules
from app.core.config import settings

app = FastAPI(
    title="DiamondCode - Yaşlı Sağlığı İzleme API",
    version="0.1.0",
    description="Diamond Code SRS'ine göre geliştirilen MVP API'si.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Session-Token"],  # FR-05 kayan oturum
)

# Tüm uç noktalar /api altında toplanır.
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(admin_users.router, prefix="/api")
app.include_router(patients.router, prefix="/api")
app.include_router(readings.router, prefix="/api")
app.include_router(labs.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(alerts.router, prefix="/api")
app.include_router(assignments.router, prefix="/api")
app.include_router(admin_dashboard.router, prefix="/api")
app.include_router(caregivers.router, prefix="/api")
app.include_router(doctor_dashboard.router, prefix="/api")
app.include_router(doctor_requests.router, prefix="/api")
app.include_router(profile.router, prefix="/api")
