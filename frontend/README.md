# Frontend (React + TypeScript, Vite)

## Çalıştırma
```bash
cd frontend
npm install        # ilk seferde
npm run dev        # http://localhost:5173
```
Backend'in (`http://localhost:8000`) açık olması gerekir. `/api` ile başlayan istekler Vite tarafından otomatik olarak backend'e yönlendirilir (`vite.config.ts`).

## Klasör yapısı
```
src/
  api/client.ts     backend ile konuşan tek yer (fetch yardımcıları)
  pages/            her ekran bir dosya (HomePage, LoginPage, ...)
  App.tsx           sayfa yönlendirmeleri (route'lar)
  index.css         ortak stiller (SRS NFR-20/21: büyük yazı, yüksek kontrast)
```

## Yeni ekran eklemek
1. `src/pages/` altına `XxxPage.tsx` oluştur.
2. `App.tsx` içine `<Route path="/xxx" element={<XxxPage />} />` ekle.
3. Backend çağrısı gerekiyorsa `api/client.ts` içindeki `apiGet` fonksiyonunu kullan.
