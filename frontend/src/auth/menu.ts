import type { Role } from '../api/client'

// İ-11: Her rol yalnızca kendi işine yarayan bağlantıları görür.
// Giriş yapmış kullanıcıya "Ana sayfa" gösterilmez; logoya basınca paneline gider.
// Menüye bağlantı eklemek isteyen bu dosyayı değiştirmeden önce Reyhan'a haber verir.
export type MenuItem = { to: string; label: string; badge?: boolean }

export const MENU: Record<Role, MenuItem[]> = {
  HASTA: [
    { to: '/panel', label: 'Panelim' },
    { to: '/olcumler', label: 'Ölçüm gir' },
    { to: '/uyarilar', label: 'Uyarılarım', badge: true },
    { to: '/laboratuvar', label: 'Tahlillerim' },
    { to: '/doktorum', label: 'Doktorum' }, // CR-05: hasta doktorunu seçer (Elif)
    { to: '/bakicilarim', label: 'Yakınlarım' },
    { to: '/profil', label: 'Profil' },
  ],
  DOKTOR: [
    { to: '/panel', label: 'Hastalarım' },
    { to: '/uyarilar', label: 'Uyarılar', badge: true },
    { to: '/kurallar', label: 'Kurallar' },
  ],
  BAKICI: [
    { to: '/panel', label: 'Baktığım kişiler' },
    // Tutanakta yalnızca "Baktığım kişiler" yazıyor; bakıcı uyarı listesine başka yoldan
    // ulaşamadığı için Uyarılar da bırakıldı (PR açıklamasında belirtildi).
    { to: '/uyarilar', label: 'Uyarılar', badge: true },
  ],
  YONETICI: [
    { to: '/yonetici/onay-bekleyenler', label: 'Onay bekleyenler' },
    { to: '/yonetici/doktor-atamalari', label: 'Atamalar' },
    { to: '/yonetici/kullanicilar', label: 'Kullanıcılar' },
  ],
}
