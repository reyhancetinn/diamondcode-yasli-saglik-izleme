"""Performans ve yük testi (SRS NFR-12, NFR-13, NFR-14, NFR-15).

Ön koşul: hasta 1'de ~10.000 ölçüm (seed10k.py), seed'deki eşik kuralı (≥250) ACTIVE,
backend http://localhost:8000 adresinde çalışıyor.

Ölçümler istemci tarafında (istek gönderimi -> yanıtın tamamı) alınır.
"""
import asyncio
import json
import statistics
import sys
from pathlib import Path
import time
from datetime import datetime, timedelta, timezone

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.core.security import create_access_token  # noqa: E402

BASE = "http://localhost:8000/api"
H = {
    "hasta": {"Authorization": f"Bearer {create_access_token(3, 'HASTA')}"},
    "doktor": {"Authorization": f"Bearer {create_access_token(2, 'DOKTOR')}"},
    "bakici": {"Authorization": f"Bearer {create_access_token(4, 'BAKICI')}"},
    "yonetici": {"Authorization": f"Bearer {create_access_token(1, 'YONETICI')}"},
}
_tick = 0
START = datetime.now(timezone.utc) - timedelta(hours=6)


def p95(xs):
    xs = sorted(xs)
    return xs[max(0, int(round(0.95 * len(xs))) - 1)]


def summary(name, xs, target=None, kind="p95"):
    d = {
        "ad": name, "n": len(xs),
        "ort_ms": round(statistics.mean(xs) * 1000), "p95_ms": round(p95(xs) * 1000),
        "maks_ms": round(max(xs) * 1000),
    }
    if target is not None:
        val = d["p95_ms"] if kind == "p95" else d["ort_ms"]
        d["hedef"] = f"{kind} ≤ {target} ms"
        d["sonuc"] = "KARŞILANDI" if val <= target else "KARŞILANMADI"
    print(json.dumps(d, ensure_ascii=False))
    return d


def reading_body(value=120, rtype="GLUCOSE", unit="mg/dL"):
    global _tick
    _tick += 1
    t = START + timedelta(seconds=_tick)  # DATETIME saniye hassasiyetinde; her ölçüm ayrı saniye
    return {"reading_type": rtype, "value_primary": value, "unit": unit, "measured_at": t.isoformat()}


async def timed(client, method, url, **kw):
    t0 = time.perf_counter()
    r = await client.request(method, url, **kw)
    dt = time.perf_counter() - t0
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {url} -> {r.status_code} {r.text[:200]}")
    return dt, r


async def patient_panel(client):
    """Hasta panelinin açılışı: tarayıcının yaptığı 3 isteğin paralel gönderimi."""
    t0 = time.perf_counter()
    await asyncio.gather(
        timed(client, "GET", f"{BASE}/patients/accessible", headers=H["hasta"]),
        timed(client, "GET", f"{BASE}/patients/1/readings?days=7", headers=H["hasta"]),
        timed(client, "GET", f"{BASE}/alerts", headers=H["hasta"]),
    )
    return time.perf_counter() - t0


async def main():
    results = []
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=200)) as c:
        # ısınma
        for _ in range(3):
            await patient_panel(c)

        # NFR-12: 10.000 ölçümlü hastada panel ve geçmiş sayfaları (p95 ≤ 3 sn)
        results.append(summary("NFR-12 Hasta paneli (3 istek)", [await patient_panel(c) for _ in range(30)], 3000))
        # Ekran gibi: seçilen tek tür (kan şekeri). Bilgi için tüm türler birlikte de ölçülür.
        for days in (7, 30, 90):
            xs = [(await timed(c, "GET", f"{BASE}/patients/1/readings?days={days}&reading_type=GLUCOSE",
                               headers=H["hasta"]))[0] for _ in range(20)]
            results.append(summary(f"NFR-12 Ölçüm geçmişi {days} gün (ekrandaki gibi, tek tür)", xs, 3000))
        xs = [(await timed(c, "GET", f"{BASE}/patients/1/readings?days=90", headers=H["hasta"]))[0]
              for _ in range(10)]
        results.append(summary("Bilgi: 90 gün, 6 türün tamamı (~10.000 satır)", xs, 3000))
        xs = [(await timed(c, "GET", f"{BASE}/doctor/dashboard", headers=H["doktor"]))[0] for _ in range(30)]
        results.append(summary("NFR-12 Doktor paneli", xs, 3000))
        xs = [(await timed(c, "GET", f"{BASE}/admin/dashboard", headers=H["yonetici"]))[0] for _ in range(30)]
        results.append(summary("NFR-12 Yönetici paneli", xs, 3000))

        # NFR-13: ölçüm kaydı (p95 ≤ 2 sn) — kural motoru dahil
        xs = [(await timed(c, "POST", f"{BASE}/patients/1/readings", headers=H["hasta"],
                           json=reading_body(110 + i % 40)))[0] for i in range(50)]
        results.append(summary("NFR-13 Ölçüm kaydı", xs, 2000))

        # NFR-14: ölçümden uyarı üretimine (p95 ≤ 5 sn). Uyarı aynı yanıtta döner.
        xs = []
        for i in range(30):
            dt, r = await timed(c, "POST", f"{BASE}/patients/1/readings", headers=H["hasta"],
                                json=reading_body(260 + i))
            assert r.json()["triggered_alerts"], "uyarı üretilmedi"
            xs.append(dt)
        results.append(summary("NFR-14 Ölçüm → uyarı", xs, 5000))

        # NFR-15: 100 eş zamanlı kullanıcı, her biri karışık 10 işlem (ortalama ≤ 2 sn)
        roles = ["hasta", "doktor", "bakici", "yonetici"]

        async def user(k):
            role = roles[k % 4]
            h = H[role]
            out = []
            for j in range(10):
                if role == "hasta":
                    req = [("GET", "/patients/1/readings?days=7&reading_type=GLUCOSE", None), ("GET", "/alerts", None),
                           ("POST", "/patients/1/readings", reading_body(100 + (k + j) % 50))][j % 3]
                elif role == "doktor":
                    req = [("GET", "/doctor/dashboard", None), ("GET", "/patients/1/readings?days=30&reading_type=GLUCOSE", None),
                           ("GET", "/alerts", None)][j % 3]
                elif role == "bakici":
                    req = [("GET", "/patients/1/readings?days=7&reading_type=BP", None), ("GET", "/alerts", None)][j % 2]
                else:
                    req = [("GET", "/admin/dashboard", None), ("GET", "/admin/users", None)][j % 2]
                m, path, body = req
                dt, _ = await timed(c, m, BASE + path, headers=h, json=body)
                out.append(dt)
            return out

        t0 = time.perf_counter()
        per = await asyncio.gather(*(user(k) for k in range(100)))
        wall = time.perf_counter() - t0
        xs = [x for u in per for x in u]
        d = summary("NFR-15 100 eş zamanlı kullanıcı (1000 istek)", xs, 2000, kind="ort")
        d["toplam_sure_sn"] = round(wall, 1)
        d["istek_saniye"] = round(len(xs) / wall, 1)
        print(json.dumps({"NFR-15 ek": {"toplam_sure_sn": d["toplam_sure_sn"], "istek_saniye": d["istek_saniye"]}},
                         ensure_ascii=False))
        results.append(d)

        # Bilgi: giriş (bcrypt 12 tur bilerek yavaştır, NFR-02)
        xs = [(await timed(c, "POST", f"{BASE}/auth/login",
                           json={"email": "doktor@demo.local", "password": "Demo1234!Demo"}))[0] for _ in range(10)]
        results.append(summary("Bilgi: Giriş (bcrypt)", xs))

    with open(str(Path(__file__).with_name("sonuclar.json")), "w") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)


asyncio.run(main())
