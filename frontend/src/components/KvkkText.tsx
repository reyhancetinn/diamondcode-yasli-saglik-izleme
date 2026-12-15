// KVKK aydınlatma metninin tamamı (FR-01, NFR-05).
// Kayıt ekranındaki pencerede ve /kvkk-aydinlatma-metni sayfasında aynı metin gösterilir.
// Not: Bu bir eğitim projesidir; metin, gerçek bir kurumun hukuken onaylanmış metni değildir.

export const KVKK_VERSION = 'Sürüm 1.0 · Aralık 2026'

export default function KvkkText({ headingLevel = 2 }: { headingLevel?: 2 | 3 }) {
  const H = headingLevel === 2 ? 'h2' : 'h3'
  return (
    <div className="kvkk-text">
      <p className="muted">{KVKK_VERSION}</p>
      <p>
        Bu metin, 6698 sayılı Kişisel Verilerin Korunması Kanunu (KVKK) 10. maddesi uyarınca, Akıllı Yaşlı Sağlığı
        İzleme ve Erken Uyarı Sistemi'ni kullanırken kişisel verilerinizin nasıl işlendiğini açıklamak için
        hazırlanmıştır.
      </p>

      <H>1. Veri sorumlusu</H>
      <p>
        Sistem, Kocaeli Sağlık ve Teknoloji Üniversitesi Yazılım Laboratuvarı I dersi kapsamında TreadLine ekibi
        tarafından geliştirilen bir eğitim projesidir. Bu sürümde veri sorumlusu, sistemi işleten proje ekibidir.
      </p>

      <H>2. Hangi verilerinizi işliyoruz?</H>
      <ul>
        <li>
          <strong>Kimlik ve iletişim:</strong> ad soyad, e-posta, telefon (isteğe bağlı), T.C. kimlik numarası
          (isteğe bağlı; şifrelenerek saklanır).
        </li>
        <li>
          <strong>Hesap bilgileri:</strong> rol talebiniz, şifrenizin geri çözülemeyen özeti (şifrenizin kendisi
          saklanmaz), hesap durumu.
        </li>
        <li>
          <strong>Hasta bilgileri:</strong> doğum tarihi, cinsiyet, boy, acil durumda aranacak kişi.
        </li>
        <li>
          <strong>Sağlık verileri (özel nitelikli kişisel veri):</strong> girdiğiniz ölçümler (kan şekeri, tansiyon,
          nabız, SpO₂, vücut ısısı, kilo), laboratuvar sonuçları, bu verilerden oluşan uyarılar ve doktor notları.
        </li>
        <li>
          <strong>Doktorlar için:</strong> ruhsat numarası, uzmanlık alanı ve kurum.
        </li>
        <li>
          <strong>İşlem güvenliği kayıtları:</strong> giriş denemeleri, yapılan işlemler, işlem zamanı ve IP adresi.
          Bu kayıtlara ölçüm değeri gibi sağlık bilgisi yazılmaz.
        </li>
      </ul>

      <H>3. Verilerinizi hangi amaçlarla işliyoruz?</H>
      <ul>
        <li>Hesabınızı oluşturmak ve kimliğinizi doğrulamak,</li>
        <li>Sağlık ölçümlerinizi kaydetmek, geçmişini ve değişimini göstermek,</li>
        <li>Doktorunuzun onayladığı kurallara göre riskli değerlerde uyarı oluşturmak,</li>
        <li>Uyarıları size, atanmış doktorunuza ve izin verdiğiniz bakıcılara göstermek,</li>
        <li>Yetkisiz erişimi önlemek ve sistem güvenliğini sağlamak.</li>
      </ul>
      <p>
        Sistem tanı koymaz, tedavi önermez ve acil durum hizmeti yerine geçmez. Acil bir durumda 112'yi arayın.
      </p>

      <H>4. Hukuki sebepler</H>
      <p>
        Kimlik, iletişim ve hesap bilgileriniz; hizmetin sunulması için gerekli olması (KVKK m. 5/2-c) ve sistem
        güvenliği için veri sorumlusunun meşru menfaati (KVKK m. 5/2-f) sebebiyle işlenir. Sağlık verileriniz özel
        nitelikli kişisel veridir ve KVKK m. 6 kapsamında <strong>açık rızanıza</strong> dayanılarak işlenir.
      </p>

      <H>5. Verileriniz kimlerle paylaşılır?</H>
      <ul>
        <li>
          <strong>Doktorunuz:</strong> Yalnızca sistem yöneticisinin size atadığı doktor sağlık verilerinizi görür.
          Atama sona erince erişimi de sona erer.
        </li>
        <li>
          <strong>Bakıcılarınız:</strong> Yalnızca sizin izin verdiğiniz bakıcılar, yalnızca izin verdiğiniz kapsamda
          (ör. ölçümleri görme, uyarı alma) verilerinizi görür. İzni istediğiniz an geri alabilirsiniz.
        </li>
        <li>
          <strong>Sistem yöneticisi:</strong> Hesapları yönetir; sağlık verilerinizi göremez.
        </li>
        <li>
          Verileriniz üçüncü kişilere satılmaz, reklam amacıyla kullanılmaz, yurt dışına aktarılmaz ve harici bir
          yapay zekâ hizmetine gönderilmez.
        </li>
      </ul>

      <H>6. Verileriniz nasıl toplanır?</H>
      <p>
        Verileriniz, sizin veya yetkilendirdiğiniz kişilerin (doktor, bakıcı) sistemdeki formlara girdiği bilgilerle
        elektronik ortamda toplanır. Güvenlik kayıtları sistem tarafından otomatik oluşturulur.
      </p>

      <H>7. Ne kadar süre saklanır?</H>
      <p>
        Verileriniz hesabınız açık olduğu sürece saklanır. Hatalı girilen ölçümler silinmez, “iptal edildi” olarak
        işaretlenir; böylece geçmiş değiştirilemez. Hesabınız kapatıldığında verileriniz ilgili mevzuatta öngörülen
        süreler sonunda silinir, yok edilir veya anonim hâle getirilir. Güvenlik kayıtları değiştirilemez şekilde
        tutulur.
      </p>

      <H>8. Haklarınız (KVKK m. 11)</H>
      <p>Veri sorumlusuna başvurarak şunları talep edebilirsiniz:</p>
      <ul>
        <li>Kişisel verilerinizin işlenip işlenmediğini öğrenme ve işlendiyse bilgi isteme,</li>
        <li>İşlenme amacını ve amacına uygun kullanılıp kullanılmadığını öğrenme,</li>
        <li>Verilerinizin aktarıldığı kişileri bilme,</li>
        <li>Eksik veya yanlış işlenmişse düzeltilmesini isteme,</li>
        <li>Şartlar oluştuğunda silinmesini veya yok edilmesini isteme,</li>
        <li>Düzeltme ve silme işlemlerinin aktarıldığı kişilere bildirilmesini isteme,</li>
        <li>Yalnızca otomatik sistemlerle analiz edilmesi sonucu aleyhinize bir sonuç çıkmasına itiraz etme,</li>
        <li>Kanuna aykırı işleme nedeniyle zarara uğrarsanız zararın giderilmesini isteme.</li>
      </ul>
      <p>
        Profil bilgilerinizi “Profilim” ekranından kendiniz düzeltebilirsiniz. Diğer talepleriniz için sistem
        yöneticisine başvurabilirsiniz.
      </p>

      <H>9. Açık rıza</H>
      <p>
        Kayıt ekranındaki onay kutusunu işaretleyerek bu metni okuduğunuzu ve sağlık verilerinizin yukarıdaki
        amaçlarla işlenmesine açık rıza verdiğinizi belirtirsiniz. Onay vermeden hesap açılamaz. Onay zamanınız
        kayıt altına alınır ve “Profilim” ekranında görünür.
      </p>
    </div>
  )
}
