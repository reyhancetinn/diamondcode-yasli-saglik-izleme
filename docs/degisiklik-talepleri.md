# Değişiklik Talepleri (CR)

Yönerge bölüm 4.2: SRS'te olmayan bir özellik, farklı bir iş kuralı ya da kapsam değişikliği ortaya çıktığında değişiklik talebi (CR) kaydı açılır. Her kayıtta istenen değişiklik, gerekçe, etkilenen modüller, süre ve kapsam etkisi ile müşterinin kararı yer alır.

- **Geliştirici:** TreadLine · **Müşteri (SRS sahibi):** Diamond Code
- **Kaynak:** Diamond Code SRS (Akıllı Yaşlı Sağlığı İzleme ve Erken Uyarı Sistemi), Toplantı 1 tutanağı (onaylı, 9 Aralık 2026)

## Özet

| Kod | Değişiklik | SRS | Müşteri kararı | Durum |
|---|---|---|---|---|
| CR-01 | Veritabanı PostgreSQL yerine MySQL 8 | 2.7 | Onaylandı (Toplantı 1, madde 14) | Uygulandı |
| CR-02 | Altı modül MVP dışına alındı, sonraki aşamaya ertelendi | FR-03 ve ilgili modüller | Onaylandı (Toplantı 1, madde 2) | Uygulandı (bilinen sapma) |
| CR-03 | Otomatik yedekleme bu sürümde yok | NFR-30 | Bekleniyor (Toplantı 2, soru 3) | Açık |

---

## CR-01 – Veritabanı: PostgreSQL yerine MySQL 8

| Alan | İçerik |
|---|---|
| **Tarih** | 7 Aralık 2026 (talep) · 9 Aralık 2026 (müşteri onayı) |
| **Talep eden** | TreadLine |
| **İstenen değişiklik** | SRS bölüm 2.7'de önerilen PostgreSQL yerine MySQL 8 kullanılması. |
| **Gerekçe** | Ekibin dört üyesinin bilgisayarında MySQL kurulu ve ders kapsamında kullanılıyor; kurulum ve öğrenme süresi kısalıyor. SRS'te PostgreSQL yalnızca öneri olarak işaretli ([Ö], bölüm 2.7 ve 13.4). |
| **Etkilenen modüller** | `db/schema.sql`, `db/seed.sql`, backend veritabanı bağlantısı (`app/db/session.py`, PyMySQL). |
| **Veri modeli etkisi** | Yok. 12 tablo, alanlar ve kısıtlar aynı kaldı. DATETIME, ENUM ve TEXT türleri MySQL'de karşılanıyor. |
| **Süre ve kapsam etkisi** | Kapsam değişmedi. Süre olumlu etkilendi (ek kurulum yok). |
| **Müşteri kararı** | **Onaylandı** (Toplantı 1, madde 14). Not: MySQL **8.0.16 veya üstü** kullanılmalı (CHECK kısıtları için); SRS 2.7'deki PostgreSQL ifadesi teslim belgelerinde güncellenmeli. |
| **Uygulama** | MySQL 8.4 kullanıldı. CHECK kısıtları şemada tanımlı. CI testleri MySQL 8 üzerinde çalışıyor. Rapor teknoloji bölümünde PostgreSQL yerine MySQL 8 yazılacak. |

---

## CR-02 – Altı modülün sonraki aşamaya ertelenmesi

| Alan | İçerik |
|---|---|
| **Tarih** | 7 Aralık 2026 (talep) · 9 Aralık 2026 (müşteri onayı) |
| **Talep eden** | TreadLine |
| **İstenen değişiklik** | Aşağıdaki modüllerin bu teslimde (MVP) yapılmaması, sonraki aşamaya bırakılması: <br>1. Yapay zekâ asistanı <br>2. Çok faktörlü doğrulama (MFA, FR-03) <br>3. Cihazdan ölçüm içe aktarma <br>4. E-posta bildirimi ve eskalasyon <br>5. EKG kayıtları <br>6. PDF rapor |
| **Gerekçe** | Bu modüller gerçek cihaz, e-posta servisi ve yapay zekâ altyapısı gibi dış bağımlılıklar gerektiriyor. Ders süresi içinde çekirdek akışların ("ölçüm → kural → uyarı → doktor incelemesi") eksiksiz ve test edilmiş teslim edilmesi önceliklendirildi. |
| **Korunanlar** | Uyarılar uygulama içinde (Uyarı Merkezi) görünüyor (BR-38). Hasta, doktor ve yönetici panelleri yapıldı (hocanın "raporlama ve/veya dashboard" şartı). **12 tablolu veri modeli aynen korundu**; ertelenen modüller sonradan eklenebilir. Denetim günlüğü (AuditLogs) ertelenmedi, uygulandı. |
| **Etkilenen modüller** | Kimlik doğrulama (MFA), bildirim, EKG, raporlama, yapay zekâ katmanı. |
| **Süre ve kapsam etkisi** | MVP kapsamı daraldı; çekirdek dört akış (kayıt → onay → atama; kural → ölçüm → uyarı → inceleme; bakıcı izni; laboratuvar) tam olarak yapıldı. |
| **Müşteri kararı** | **Onaylandı** (Toplantı 1, madde 2). Not: MFA SRS'te doktor ve yönetici için zorunlu (FR-03); ertelenmesi kabul edildi, **"bilinen sapma / sonraki aşama"** olarak belgelenmeli ve giriş akışı MFA sonradan eklenebilecek şekilde kurulmalı. |
| **Uygulama** | Giriş akışında şifre doğrulaması ayrı bir adım olarak yazıldı (`authenticate()`); MFA ikinci adım olarak bu noktaya eklenebilir. Bu sapma raporun "bilinen sapmalar" kısmında listelenecek. |
| **MVP onayı** | Yönerge 4.2: değişiklik ders sorumlusunun onayladığı MVP kapsamını etkiliyorsa ayrıca onay alınmalı. |

---

## CR-03 – Otomatik yedekleme bu sürümde yok

| Alan | İçerik |
|---|---|
| **Tarih** | 14 Aralık 2026 |
| **Talep eden** | TreadLine |
| **İstenen değişiklik** | SRS NFR-30'daki otomatik yedeklemenin (günlük tam + saatlik artımlı, şifreli) bu sürümde yapılmaması. |
| **Gerekçe** | Yedekleme bir sunucu ve işletim ortamı (zamanlanmış görev, şifreli depolama) gerektiriyor; uygulama bu teslimde yalnızca yerel ortamda çalıştırılıyor. SRS'teki RPO/RTO hedefleri öneri olarak işaretli (13.4), ancak yedekleme gereksiniminin kendisi bu sürümde karşılanmıyor. |
| **Etkilenen modüller** | Altyapı / dağıtım. Uygulama kodu etkilenmiyor. |
| **Mevcut durum** | Yönetici panelinde yedek durumu kartı var (Toplantı 1, madde 13) ve uydurma tarih göstermek yerine **"Yapılandırılmadı"** yazıyor. Veritabanı `db/schema.sql` + `db/seed.sql` ile yeniden kurulabiliyor. |
| **Süre ve kapsam etkisi** | Kapsam daralıyor; ek süre gerekmiyor. |
| **Müşteri kararı** | **Bekleniyor.** Toplantı 2'de Diamond Code'a soruldu (soru 3). Cevap gelince buraya yazılacak. |
| **Durum** | Açık |
