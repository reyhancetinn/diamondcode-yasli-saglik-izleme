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
  core/security.py şifre hash'leme (bcrypt) ve JWT üretme/çözme
  db/session.py    veritabanı bağlantısı (tablolar db/schema.sql ile kurulur)
  api/deps.py      ortak yetki: get_current_user, require_role, Role
  api/             uç noktalar; her modül bir dosya (health.py, auth.py, readings.py ...)
  services/        ortak iş mantığı (audit.py: log_action, rule_engine.py ...)
tests/             pytest testleri (conftest.py: ortak test ayarları)
```

## Yeni uç nokta eklemek
1. `app/api/` altına `xxx.py` oluştur, içinde `router = APIRouter(tags=["xxx"])` tanımla.
2. `app/main.py` içine `app.include_router(xxx.router, prefix="/api")` ekle.
3. `tests/` altına testini yaz.

## Yetki kontrolü (giriş yapmış kullanıcı ve rol)
```python
from fastapi import Depends
from app.api.deps import CurrentUser, Role, get_current_user, require_role

@router.get("/ornek")
def ornek(user: CurrentUser = Depends(get_current_user)):      # giriş yapmış herkes
    ...

@router.post("/rules")
def kural_olustur(user: CurrentUser = Depends(require_role(Role.DOKTOR))):   # yalnızca doktor
    ...
```
- Token yok/geçersiz/süresi dolmuş veya hesap pasif → **401**
- Rol uygun değil → **403** ve `AuditLogs`'a `ACCESS_DENIED` kaydı
- Rol token'dan değil veritabanından okunur.

## Denetim kaydı
```python
from app.services.audit import log_action
log_action(db, "READING_VOID", "SUCCESS", user_id=user.user_id, patient_id=pid,
           entity_type="HealthReadings", entity_id=reading_id)
db.commit()
```
`details` alanına sağlık verisi yazılmaz.

## Testlerde giriş yapmış kullanıcı
```python
from tests.conftest import SEED_USERS

def test_ornek(client, auth_header):
    r = client.get("/api/...", headers=auth_header(SEED_USERS["doktor"]))
```
Veritabanı testleri her testin sonunda geri alınır (kalıcı değişiklik bırakmaz). MySQL kapalıysa atlanır.
