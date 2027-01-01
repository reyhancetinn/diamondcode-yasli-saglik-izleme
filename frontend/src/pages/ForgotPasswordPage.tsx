import { Link } from 'react-router-dom'

// İ-10: Bu sürümde e-posta servisi yok; bu yüzden "bağlantı gönder" formu kaldırıldı
// (e-posta gitmediği hâlde "gönderildi" diyordu). Şifresini unutan kullanıcı yöneticiye
// başvurur; yönetici Kullanıcılar ekranından tek kullanımlık sıfırlama bağlantısı oluşturur
// (CR-07). Bağlantı /sifre-sifirla sayfasını açar.
// Backend'deki /api/auth/password-reset/request uç noktası e-posta servisi eklendiğinde
// kullanılmak üzere duruyor.
export default function ForgotPasswordPage() {
  return (
    <section className="form-card">
      <h1>Şifremi unuttum</h1>
      <p className="alert alert-warn" role="status">
        Bu sürümde e-posta gönderilmiyor.
      </p>
      <p>
        Şifrenizi unuttuysanız <strong>sistem yöneticisine</strong> başvurun. Yönetici size 24 saat geçerli, tek
        kullanımlık bir <strong>şifre sıfırlama bağlantısı</strong> iletir. Bağlantıyı açıp yeni şifrenizi belirleyin.
      </p>
      <p className="muted">
        Şifrenizi biliyorsanız, giriş yaptıktan sonra <strong>Profil</strong> ekranından değiştirebilirsiniz.
      </p>
      <p>
        <Link to="/giris" className="btn btn-primary">
          Giriş sayfasına dön
        </Link>
      </p>
    </section>
  )
}
