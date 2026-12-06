# Backend (Python · FastAPI)

## Çalıştırma
Proje kökünde `.env` dosyası olmalı (`.env.example`'dan kopyalanır) ve MySQL çalışıyor olmalı.

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- API: http://localhost:8000
- Otomatik API dokümanı (Swagger): http://localhost:8000/docs
- Sağlık kontrolü: http://localhost:8000/api/health → `{"status":"ok","database":"ok"}`

## Testler
```bash
cd backend
pytest
```

## Klasör yapısı
```
app/
  main.py          uygulama giriş noktası, router'lar burada eklenir
  core/config.py   .env'den okunan ayarlar
  db/session.py    veritabanı bağlantısı (tablolar db/schema.sql ile kurulur)
  api/             uç noktalar; her modül bir dosya (health.py, auth.py, readings.py ...)
tests/             pytest testleri
```

## Yeni uç nokta eklemek
1. `app/api/` altına `xxx.py` oluştur, içinde `router = APIRouter(tags=["xxx"])` tanımla.
2. `app/main.py` içine `app.include_router(xxx.router, prefix="/api")` ekle.
3. `tests/` altına testini yaz.
