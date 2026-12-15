"""Hasta 1'e son 90 güne yayılmış 10.000 ölçüm ekler (yük testi verisi)."""
import random
from datetime import datetime, timedelta, timezone

import sys
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.core.config import settings  # noqa: E402

random.seed(42)
now = datetime.now(timezone.utc).replace(tzinfo=None)
types = [
    ("GLUCOSE", "mg/dL", (80, 220), None),
    ("BP", "mmHg", (110, 160), (65, 95)),
    ("HEART_RATE", "bpm", (55, 100), None),
    ("SPO2", "%", (92, 99), None),
    ("TEMPERATURE", "°C", (36.0, 37.8), None),
    ("WEIGHT", "kg", (68, 74), None),
]
rows = []
span = 86 * 24 * 3600  # 4 ile 90 gün öncesi arası (seed'in son 3 günlük ölçümleriyle çakışmaz)
for i in range(10000):
    t = now - timedelta(days=4) - timedelta(seconds=int(span * i / 10000)) - timedelta(seconds=7)
    rt, unit, (lo, hi), sec = types[i % 6]
    v = round(random.uniform(lo, hi), 1) if rt in ("TEMPERATURE", "WEIGHT") else round(random.uniform(lo, hi))
    v2 = round(random.uniform(*sec)) if sec else None
    rows.append((1, 3, rt, v, v2, unit, t, "MANUAL", "ACTIVE"))

c = pymysql.connect(host=settings.DB_HOST, port=settings.DB_PORT, user=settings.DB_USER,
                    password=settings.DB_PASSWORD, database=settings.DB_NAME, charset="utf8mb4")
with c.cursor() as cur:
    cur.executemany(
        "INSERT INTO HealthReadings (patient_id, entered_by_user_id, reading_type, value_primary, value_secondary,"
        " unit, measured_at, source, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        rows,
    )
    # NFR-14 ölçümü için seed'deki test eşik kuralını onaylı ve aktif yap (demo kuralı, klinik değil)
    cur.execute(
        "UPDATE AlertRules SET approval_status='ACTIVE', approved_by_user_id=2, approved_at=UTC_TIMESTAMP()"
        " WHERE rule_id=1"
    )
c.commit()
with c.cursor() as cur:
    cur.execute("SELECT COUNT(*) FROM HealthReadings WHERE patient_id=1")
    print("hasta 1 ölçüm sayısı:", cur.fetchone()[0])
