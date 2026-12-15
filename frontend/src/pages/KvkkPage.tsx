import KvkkText from '../components/KvkkText'

// KVKK aydınlatma metni sayfası: giriş yapmadan da okunabilir (FR-01, NFR-05).
export default function KvkkPage() {
  return (
    <section className="form-card kvkk-page">
      <h1>KVKK Aydınlatma Metni</h1>
      <KvkkText />
    </section>
  )
}
