import { useState } from 'react'

type Props = {
  id: string
  value: string
  onChange: (value: string) => void
  autoComplete: 'current-password' | 'new-password'
}

// Şifre alanı + "Göster / Gizle" düğmesi. Yaşlı kullanıcılar için simge yalnız
// bırakılmaz, yanına yazı eklenir (NFR-17, NFR-21: büyük dokunma hedefi).
export default function PasswordInput({ id, value, onChange, autoComplete }: Props) {
  const [visible, setVisible] = useState(false)
  return (
    <div className="password-field">
      <input
        id={id}
        type={visible ? 'text' : 'password'}
        autoComplete={autoComplete}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        spellCheck={false}
        autoCapitalize="off"
      />
      <button
        type="button"
        className="password-toggle"
        aria-controls={id}
        aria-pressed={visible}
        aria-label={visible ? 'Şifreyi gizle' : 'Şifreyi göster'}
        onClick={() => setVisible((v) => !v)}
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
          <circle cx="12" cy="12" r="3" />
          {visible && <path d="M4 4l16 16" />}
        </svg>
        <span>{visible ? 'Gizle' : 'Göster'}</span>
      </button>
    </div>
  )
}
