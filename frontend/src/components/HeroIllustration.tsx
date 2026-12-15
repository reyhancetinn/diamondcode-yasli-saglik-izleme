// Ana sayfa görseli: özgün çizim (telifli görsel yok). Yalnızca süs amaçlı,
// ekran okuyuculardan gizli. Renkler uygulamanın lacivert / açık mavi paletinden.
export default function HeroIllustration() {
  return (
    <svg className="hero-art" viewBox="0 0 420 360" aria-hidden="true" focusable="false">
      <circle cx="215" cy="185" r="158" fill="#e8f1f7" />
      <circle cx="350" cy="62" r="44" fill="#d6e6f0" />
      <circle cx="62" cy="300" r="30" fill="#d6e6f0" />

      {/* Kalp */}
      <path
        d="M210 292 C122 234 82 184 110 132 C134 90 190 94 210 136 C230 94 286 90 310 132 C338 184 298 234 210 292 Z"
        fill="#ffffff" stroke="#0b3d5c" strokeWidth="7" strokeLinejoin="round"
      />
      {/* Nabız çizgisi */}
      <path
        d="M30 190 H138 L156 160 L176 226 L198 118 L218 208 L232 190 H392"
        fill="none" stroke="#c93c3c" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"
      />

      {/* Kan şekeri: damla */}
      <g transform="translate(70 92)">
        <circle r="36" fill="#ffffff" stroke="#c9d6df" strokeWidth="3" />
        <path d="M0 -20 C-9 -6 -14 2 -14 9 a14 14 0 0 0 28 0 C14 2 9 -6 0 -20 Z" fill="#0b3d5c" />
      </g>

      {/* Oksijen (SpO2) */}
      <g transform="translate(352 62)">
        <circle r="34" fill="#ffffff" stroke="#c9d6df" strokeWidth="3" />
        <text x="-2" y="9" textAnchor="middle" fontSize="26" fontWeight="800" fill="#0b3d5c" fontFamily="system-ui, sans-serif">O</text>
        <text x="13" y="15" textAnchor="middle" fontSize="14" fontWeight="800" fill="#0b3d5c" fontFamily="system-ui, sans-serif">2</text>
      </g>

      {/* Vücut ısısı: termometre */}
      <g transform="translate(356 292)">
        <circle r="36" fill="#ffffff" stroke="#c9d6df" strokeWidth="3" />
        <rect x="-5" y="-22" width="10" height="28" rx="5" fill="none" stroke="#0b3d5c" strokeWidth="4" />
        <circle cy="12" r="9" fill="#c93c3c" stroke="#0b3d5c" strokeWidth="4" />
        <path d="M0 -6 V8" stroke="#c93c3c" strokeWidth="4" strokeLinecap="round" />
      </g>
    </svg>
  )
}
