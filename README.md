# Akıllı Yaşlı Sağlığı İzleme ve Erken Uyarı Sistemi

KOSTÜ · Yazılım Laboratuvarı I · 2026–2027 Güz · **Proje 2**

Bu repo, **Diamond Code** grubunun Proje 1'de hazırladığı SRS dokümanı temel alınarak geliştirilen web uygulamasının kaynak kodunu içerir. Diamond Code bu projede **müşteri**, biz **yazılım geliştirme ekibiyiz**.

> ⚠️ Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez. Demo verileri kurgusaldır; uyarı kurallarındaki eşikler **yalnızca test amaçlıdır**, klinik olarak onaylanmış değildir.

## Ekip

| Üye | Öğrenci No | Sorumluluk |
|---|---|---|
| Reyhan Nur Çetin | 240501013 | Backend: kural motoru, uyarılar, yetki katmanı |
| _Üye 2_ | | Backend |
| _Üye 3_ | | Frontend |
| _Üye 4_ | | Frontend + test + dokümantasyon |

## Proje yönetimi

- **GitHub Projects (ana pano):** _link eklenecek_
- **Trello (süreç panosu):** _link eklenecek_

## Teknolojiler

| Katman | Teknoloji | Neden |
|---|---|---|
| Frontend | React + TypeScript (Vite) | SRS'in önerisi; bileşen tabanlı, geniş ekosistem |
| Backend | Python · FastAPI | Hızlı geliştirme, otomatik doğrulama (Pydantic), kolay test |
| Veritabanı | PostgreSQL | İlişkisel model, kısıtlar (FK, UNIQUE, CHECK) |
| ORM / Migration | SQLAlchemy + Alembic | Şema değişikliklerinin sürüm kontrolü |
| Kimlik doğrulama | JWT + bcrypt | Rol bazlı yetkilendirme (RBAC) |
| Test | pytest | Birim ve yetki testleri |

## Klasör yapısı

```
backend/    FastAPI uygulaması
frontend/   React uygulaması
docs/       Toplantı tutanakları, test raporları, CR kayıtları
```

## Kurulum

> Proje iskeleti (DC-01) tamamlandığında bu bölüm güncellenecektir.

1. Repoyu klonlayın: `git clone <repo-url>`
2. `.env.example` dosyasını `.env` olarak kopyalayın ve değerleri doldurun.
3. Backend ve frontend çalıştırma adımları: _DC-01 ile eklenecek_

## Çalışma kuralları

- `main` dalına doğrudan push yapılmaz; her değişiklik **Pull Request** ile gelir ve **en az bir başka üye** onaylar.
- Branch adı: `tür/issue-no-kısa-açıklama` → örn. `feature/3-jwt-giris`, `fix/15-tansiyon-dogrulama`
- Commit mesajı: `tür: ne yapıldı` → örn. `feat: add login endpoint with JWT`
  Türler: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`
- PR açıklamasında `Closes #<issue-no>` ve test bilgisi yer alır.
- `.env`, şifre, API anahtarı ve gerçek kişisel veri **asla** repoya eklenmez.

## Yapay zekâ kullanımı

Kullanılan yapay zekâ araçları ve amaçları Proje 2 raporunun "Yapay Zekâ Kullanım Beyanı" bölümünde belirtilmiştir.
