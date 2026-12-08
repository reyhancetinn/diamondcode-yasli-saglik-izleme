import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import HomePage from './pages/HomePage'
import LoginPage from './pages/LoginPage'

// Sayfa yönlendirmeleri burada. Yeni ekranlar (paneller vb.) buraya eklenir.
export default function App() {
  return (
    <BrowserRouter>
      <header className="topbar">
        <strong>DiamondCode</strong>
        <nav>
          <Link to="/">Ana sayfa</Link>
          <Link to="/giris">Giriş</Link>
        </nav>
      </header>
      <main className="container">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/giris" element={<LoginPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  )
}
