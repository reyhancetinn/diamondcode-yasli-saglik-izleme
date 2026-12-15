# Performans ve yük testi (NFR-12 – NFR-15)

**Tarih:** 15.12.2026 · **Sonuç:** Ölçülen 10 hedefin 10'u karşılandı.

## Ne ölçüldü?

SRS'in performans gereksinimleri (Bölüm 5) şu hedefleri koyar:

| Kimlik | Gereksinim | Hedef |
|---|---|---|
| NFR-12 | Panel ve geçmiş sayfaları, **10.000 ölçümlü** hastada | p95 ≤ 3 sn |
| NFR-13 | Ölçüm kaydı | p95 ≤ 2 sn |
| NFR-14 | Ölçüm kaydından uyarı üretimine | p95 ≤ 5 sn |
| NFR-15 | **100 eş zamanlı kullanıcıda** yanıt süresi | ortalama ≤ 2 sn |
| NFR-16 | 90 günlük rapor üretimi | ≤ 30 sn — **ölçülmedi**: PDF rapor modülü Toplantı 1'de sonraki aşamaya bırakıldı |

## Ortam ve yöntem

- **Veri:** Demo hastasına (hasta@demo.local) son 90 güne yayılmış **10.000 ölçüm** yüklendi (6 türe eşit dağılmış; `tools/yuk-testi/seed10k.py`). Seed'deki test eşik kuralı (kan şekeri ≥ 250) aktif yapıldı.
- **Uygulama:** Backend tek süreç (`uvicorn app.main:app`, demodaki gibi), MySQL 8.0, Python 3.13.
- **Makine:** 2 çekirdekli sanal makine, 7 GB bellek. İstemci (yük üreten betik) aynı makinede çalıştı; gerçek kullanımdan daha zor bir koşul.
- **Ölçüm:** `tools/yuk-testi/loadtest.py`. Süre, isteğin gönderilmesinden yanıtın tamamen alınmasına kadar istemci tarafında ölçüldü. Ham sonuçlar `tools/yuk-testi/sonuclar.json` dosyasında.
- **NFR-15 senaryosu:** 100 sanal kullanıcı (25 hasta, 25 doktor, 25 bakıcı, 25 yönetici) aynı anda başladı ve her biri 10 işlem yaptı (toplam 1.000 istek). İşlemler: panel, ölçüm geçmişi, Uyarı Merkezi, ölçüm girişi, yönetici paneli ve kullanıcı listesi.

## Sonuçlar

| Ölçüm | İstek | Ortalama | p95 | En uzun | Hedef | Sonuç |
|---|---|---|---|---|---|---|
| NFR-12 Hasta paneli (sayfa açılışındaki 3 istek) | 30 | 25 ms | 29 ms | 30 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-12 Ölçüm geçmişi, 7 gün (tek tür, ekrandaki gibi) | 20 | 7 ms | 7 ms | 8 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-12 Ölçüm geçmişi, 30 gün | 20 | 16 ms | 16 ms | 16 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-12 Ölçüm geçmişi, 90 gün | 20 | 40 ms | 43 ms | 78 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-12 Doktor paneli | 30 | 5 ms | 5 ms | 7 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-12 Yönetici paneli | 30 | 5 ms | 5 ms | 5 ms | p95 ≤ 3.000 ms | ✅ Karşılandı |
| NFR-13 Ölçüm kaydı (kural motoru dahil) | 50 | 6 ms | 7 ms | 8 ms | p95 ≤ 2.000 ms | ✅ Karşılandı |
| NFR-14 Ölçüm → uyarı (uyarı aynı yanıtta döner) | 30 | 8 ms | 8 ms | 9 ms | p95 ≤ 5.000 ms | ✅ Karşılandı |
| NFR-15 100 eş zamanlı kullanıcı (1.000 istek) | 1.000 | **805 ms** | 1.248 ms | 2.023 ms | ortalama ≤ 2.000 ms | ✅ Karşılandı |

Ek bilgiler (hedefi olmayan ölçümler):

- 90 günün **6 türü birlikte** (yaklaşık 10.000 satır tek yanıtta): ortalama 221 ms, p95 263 ms.
- NFR-15 testinin toplam süresi yaklaşık 8 sn; saniyede yaklaşık 127 istek işlendi.
- Giriş (login) ortalama 239 ms. Şifreler bcrypt ile bilerek yavaş özetlendiği için (NFR-02, kaba kuvvete karşı) bu süre normaldir. NFR-15 karışımına giriş konmadı; kullanıcılar oturum açmış kabul edildi.

## Testin bulduğu sorunlar ve düzeltmeler

İlk ölçümde NFR-12, 13 ve 14 karşılanıyordu, **NFR-15 karşılanmıyordu**:

| Deneme | Ortalama | Saniyede istek | Ne oldu? |
|---|---|---|---|
| 1 | — | — | Bazı istekler 30 sn bekleyip **hata verdi** |
| 2 | 3.721 ms | 21 | Hata yok ama hedefin üstünde |
| 3 (son) | 805 ms | 127 | Hedef karşılandı |

1. **Veritabanı bağlantı havuzu küçüktü.** SQLAlchemy varsayılanı en fazla 15 bağlantıdır; FastAPI ise aynı anda 40 isteği işleyebilir. Yoğun yükte istekler bağlantı bekleyip hata verdi. Havuz 50 bağlantıya çıkarıldı (`backend/app/db/session.py`).
2. **Ölçüm geçmişinde eksik indeks.** Tarih aralığı sorgusu hastanın tüm ölçümlerini tarıyordu. `HealthReadings (patient_id, measured_at)` indeksi eklendi (`db/schema.sql`). Önceki ölçüm sorgusu da tür başına tek satır okuyacak şekilde yeniden yazıldı.
3. **Doktor paneli tüm ölçümleri çekiyordu.** Her hastanın yalnızca son ölçümü gerekirken 10.000 satır okunuyordu. Hasta başına tek satır okuyan sorguyla 68 ms'den 5 ms'ye indi.
4. **Ekran tek türü gösterirken API tüm türleri döndürüyordu.** Ölçüm geçmişine isteğe bağlı `reading_type` filtresi eklendi; ekran yalnızca seçili türü ister.

Bu düzeltmelerden sonra tüm otomatik testler (358) yeniden çalıştırıldı ve geçti.

## Sınırlar

- Test tek bir makinede yapıldı; gerçek ağ gecikmesi ölçülmedi. Sunucuya kurulumda aynı betik o ortamda tekrar çalıştırılmalıdır.
- NFR-26'daki ölçek hedefi (1.000 hasta, yaklaşık 5 milyon ölçüm) bu testte denenmedi.
- Kurulumda backend'in birden fazla süreçle çalıştırılması (ör. `--workers 2`) eş zamanlı kullanıcı kapasitesini artırır; bu testte bilerek tek süreç kullanıldı.

## Testi yeniden çalıştırmak

MySQL ve backend çalışırken, şema ve seed yüklüyken:

```bash
python tools/yuk-testi/seed10k.py    # hasta 1'e 10.000 ölçüm ekler, test eşik kuralını aktif yapar
python tools/yuk-testi/loadtest.py   # ölçer; sonuçları tools/yuk-testi/sonuclar.json'a yazar
```

> Uyarı: Betik demo veritabanına 10.000 ölçüm ekler. Testten sonra demo verisine dönmek için `db/schema.sql` ve `db/seed.sql` yeniden yüklenir.
