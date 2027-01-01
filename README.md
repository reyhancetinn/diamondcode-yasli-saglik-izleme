# Akıllı Yaşlı Sağlığı İzleme ve Erken Uyarı Sistemi

KOSTÜ · Yazılım Laboratuvarı I · 2026–2027 Güz · **Proje 2**

Bu repo, **Diamond Code** grubunun Proje 1'de hazırladığı SRS dokümanı temel alınarak geliştirilen web uygulamasının kaynak kodunu içerir. Diamond Code bu projede **müşteri**, biz **yazılım geliştirme ekibiyiz**.

> ⚠️ Bu sistem bir tanı aracı değildir ve acil durum hizmeti yerine geçmez. Demo verileri kurgusaldır; uyarı kurallarındaki eşikler **yalnızca test amaçlıdır**, klinik olarak onaylanmış değildir.

## Ekip

| Üye | Öğrenci No |
|---|---|
| Reyhan Nur Çetin | 240501013 |
| Fatma Zehra Karavar | 240501010 |
| Elif Tuncay | 240502012 |
| Nisanur Averbek | 240502017 |

## Proje yönetimi

- **GitHub Projects (ana pano):** https://github.com/users/reyhancetinn/projects/2
- **Trello (süreç panosu):** https://trello.com/b/xQlJcZqZ/diamondcode-proje-2-surec

## Teknolojiler

| Katman | Teknoloji | Neden |
|---|---|---|
| Frontend | React + TypeScript (Vite) | SRS'in önerisi; bileşen tabanlı, geniş ekosistem |
| Backend | Python · FastAPI | Hızlı geliştirme, otomatik doğrulama (Pydantic), kolay test |
| Veritabanı | MySQL 8 (8.0.16 ve üstü) | Ekibin MySQL deneyimi; SRS veri modelindeki FK, UNIQUE, CHECK ve JSON ihtiyaçlarını karşılar |
| ORM | SQLAlchemy | Veritabanına bağlanma ve sorgular; tablolar db/schema.sql ile kurulur |
| Kimlik doğrulama | JWT + bcrypt | Rol bazlı yetkilendirme (RBAC) |
| Test | pytest | Birim ve yetki testleri |

## Klasör yapısı

```
backend/    FastAPI uygulaması
frontend/   React uygulaması
docs/       Toplantı tutanakları, test raporları, CR kayıtları
```

## Kurulum

1. Repoyu klonlayın: `git clone <repo-url>`
2. `.env.example` dosyasını `.env` olarak kopyalayın ve değerleri doldurun.
3. Veritabanını oluşturun ve şemayı yükleyin (MySQL 8.0.16 ve üstü):
   ```bash
   mysql -u root -p < db/schema.sql
   ```
4. (İsteğe bağlı) Demo verisini yükleyin:
   ```bash
   mysql -u root -p diamondcode < db/seed.sql
   ```
   > Şema, AuditLogs için iki tetikleyici (trigger) oluşturur. MySQL'i `root` ile
   > kullanıyorsanız ek ayar gerekmez. Yetkisi kısıtlı bir kullanıcıyla ikili günlük
   > (binlog) açıkken hata alırsanız şemayı `root` ile yükleyin.
5. Backend'i çalıştırın (Python 3.11+):
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload          # http://localhost:8000/api/health
   ```
6. Frontend'i çalıştırın (Node 20+), ayrı bir terminalde:
   ```bash
   cd frontend
   npm install            # Windows PowerShell'de: npm.cmd install
   npm run dev            # http://localhost:5173
   ```
   Vite, `/api` isteklerini backend'e (8000) yönlendirir.
7. Testler (MySQL çalışırken, şema ve seed yüklüyken): `cd backend && python -m pytest -q`

## Demo hesapları (seed)

Tümünün şifresi: **Demo1234!Demo** _(seed'deki hash bu şifre için üretilmiştir)_

| Rol | E-posta |
|---|---|
| Yönetici | admin@demo.local |
| Doktor | doktor@demo.local |
| Hasta | hasta@demo.local |
| Bakıcı | bakici@demo.local |

## Veritabanı yapısı

`db/schema.sql` — SRS'teki 12 tablo + Proje 3'te eklenen `AlertSeen`, `DoctorRequests` (MySQL 8, InnoDB, utf8mb4):
`Roles · Users · Patients · Doctors · PatientAssignments · DoctorRequests · HealthReadings · ECGRecords · LaboratoryResults · AlertRules · Alerts · AlertSeen · Reports · AuditLogs`

- Var olan bir veritabanını güncellemek için `db/migrations/` altındaki dosyaları sırayla çalıştırın (ör. `mysql -u root -p diamondcode < db/migrations/001_uyari_akisi.sql`). Sıfırdan kurulumda gerekmez.

- Zamanlar **UTC** saklanır, kullanıcıya Europe/Istanbul gösterilir.
- `condition_params` ve `evidence_reading_ids` **JSON** alanlardır.
- **AuditLogs salt-eklemedir (FR-53):** tablodaki tetikleyiciler her UPDATE/DELETE girişimini reddeder. Üretimde ayrıca uygulama DB kullanıcısına bu tabloda UPDATE/DELETE yetkisi verilmez.
- **T.C. kimlik no** (isteğe bağlı) uygulama düzeyinde AES-256-GCM ile şifrelenir (NFR-03). Anahtar `.env`'deki `DATA_ENCRYPTION_KEY`'dir; boşsa geliştirme için `JWT_SECRET`'tan türetilir.
- SRS'te öneri [Ö] olan PostgreSQL yerine **MySQL 8** kullanıldı; veri modeli aynen korundu.

### Demo akışı

Seed'de kan şekeri `110 → 180` yüklüdür; tetikleyici `260` ölçümü ve örnek uyarı **bilinçli olarak eklenmedi**. Demoda `260`'ı canlı girip kural motorunun uyarıyı o an üretmesini gösterin (BR-18).

## SRS'e göre güvenlik ve oturum davranışı

| Konu | Davranış | SRS |
|---|---|---|
| Şifre | En az 12 karakter, harf ve rakam içerir; bcrypt ile saklanır | FR-04, NFR-02 |
| Şifre sıfırlama | E-posta servisi bu sürümde yok. Şifresini unutan kullanıcıya yönetici Kullanıcılar ekranından 24 saat geçerli, tek kullanımlık sıfırlama bağlantısı oluşturur (CR-07). "Şifremi unuttum" ekranı bunu anlatır (İ-10). `/api/auth/password-reset/request` uç noktası e-posta servisi eklendiğinde kullanılmak üzere duruyor (geliştirmede bağlantıyı backend konsoluna yazar) | FR-04 |
| Oturum | Hareketsizlik süresi: doktor/yönetici 15 dk, hasta/bakıcı 30 dk. Her işlemde süre yeniden başlar; dolunca giriş sayfasına yönlenir | FR-05 |
| Hesap kilidi | 5 hatalı denemede 15 dk kilit | NFR-09 |
| Hesap yönetimi | Yönetici hesabı askıya alır (açık oturumu hemen kapanır), yeniden etkinleştirir, rol değiştirir; kendi hesabına bu işlemleri yapamaz | FR-07 |
| Kural devre dışı bırakma | Yönetici kuralları görür ve devre dışı bırakır; kural yazma ve onay doktordadır | FR-27, BR-26 |
| Denetim kaydı | Giriş, kayıt, atama, ölçüm, iptal, kural, uyarı geçişleri, profil ve şifre işlemleri; salt ekleme | BR-31, FR-53 |

### Bilinen sapmalar ve sonraki aşama

Diamond Code ile Toplantı 1'de kararlaştırıldığı gibi şu modüller sonraki aşamaya bırakıldı: yapay zekâ asistanı, MFA (FR-03, NFR-08), cihazdan içe aktarma, e-posta bildirimi ve eskalasyon, EKG ve PDF rapor. Ayrıca kurulum (dağıtım) aşamasına ait olanlar: TLS (NFR-01), veritabanının bekleme halinde şifrelenmesi (NFR-03'ün disk kısmı; MySQL keyring ile), otomatik yedekleme (NFR-30, Toplantı 2'de "sonraki sürüm" olarak onaylandı) ve OWASP ASVS denetimi (NFR-04).

**Performans (NFR-12–15):** 10.000 ölçümlü hasta ve 100 eş zamanlı kullanıcıyla ölçüldü; hedeflerin tamamı karşılandı. Ayrıntılar ve yeniden çalıştırma: [docs/performans-testi.md](docs/performans-testi.md).

## Çalışma kuralları

- `main` dalına doğrudan push yapılmaz; her değişiklik **Pull Request** ile gelir ve **en az bir başka üye** onaylar.
- Branch adı: `tür/issue-no-kısa-açıklama` → örn. `feature/3-jwt-giris`, `fix/15-tansiyon-dogrulama`
- Commit mesajı: `tür: ne yapıldı` → örn. `feat: add login endpoint with JWT`
  Türler: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`
- PR açıklamasında `Closes #<issue-no>` ve test bilgisi yer alır.
- `.env`, şifre, API anahtarı ve gerçek kişisel veri **asla** repoya eklenmez.

## Yapay zekâ kullanımı

Kullanılan yapay zekâ araçları ve amaçları Proje 2 raporunun "Yapay Zekâ Kullanım Beyanı" bölümünde belirtilmiştir.
