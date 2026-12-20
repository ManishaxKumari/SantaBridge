import './brand.css'

const COLORS = {
  default: { gold: '#d4af6a', ivory: '#fff1d9', dark: '#350b13' },
  ivory: { gold: '#fff1d9', ivory: '#fff1d9', dark: '#fff1d9' },
  gold: { gold: '#d4af6a', ivory: '#d4af6a', dark: '#d4af6a' },
  dark: { gold: '#350b13', ivory: '#350b13', dark: '#350b13' },
}

function BridgeMark({ className = '' }) {
  return (
    <svg className={`brand-logo-mark ${className}`} viewBox="0 0 120 78" fill="none" aria-hidden="true">
      <path d="M7 66C22 28 41 14 60 14s38 14 53 52" stroke="var(--logo-gold)" strokeWidth="2.5" strokeLinecap="round" />
      <path d="M12 66C27 39 43 29 60 29s33 10 48 37" stroke="var(--logo-gold)" strokeOpacity=".55" strokeWidth="1.2" />
      <path d="M8 66h104M20 53l5 13m14-25 4 25m17-33v33m17-33-4 33m18-25-5 25m14-13-5 13" stroke="var(--logo-gold)" strokeWidth="1.1" strokeLinecap="round" />
      <g fill="var(--logo-ivory)" stroke="var(--logo-gold)" strokeWidth="1.1" strokeLinejoin="round" strokeLinecap="round">
        <path d="M39 25c2-4 6-5 9-2l2 3-2 3-7-1-3 3-3-1zM40 30l-1 5m7-5 2 5M43 23l-1-4 3 3 3-3-1 5" />
        <path d="M51 22c2-4 6-5 9-2l2 3-2 3-7-1-3 3-3-1zM52 27l-1 5m7-5 2 5M55 20l-1-4 3 3 3-3-1 5" />
        <path d="M64 23h16c3 0 4 2 2 4l-5 5H65l-5-4zM61 33c6 3 14 3 21 0M66 24c0-5 3-8 7-8l6 3 2 4" />
        <circle cx="69" cy="17" r="2.2" fill="var(--logo-gold)" />
      </g>
      {[20, 31, 44, 60, 76, 89, 100].map((x, i) => <circle key={x} cx={x} cy={[52, 39, 31, 29, 31, 39, 52][i]} r="1.55" fill="var(--logo-ivory)" />)}
    </svg>
  )
}

export default function BrandLogo({ variant = 'wordmark', tone = 'default', size = 'default', showTagline, className = '', label = 'SantaBridge' }) {
  const tagline = showTagline ?? variant === 'primary'
  const colors = COLORS[tone] ?? COLORS.default
  return (
    <span
      className={`brand-logo brand-logo--${variant} brand-logo--${tone} brand-logo--${size} ${className}`.trim()}
      style={{ '--logo-gold': colors.gold, '--logo-ivory': colors.ivory, '--logo-dark': colors.dark }}
      role="img"
      aria-label={`${label}${tagline ? ', Sharing happiness this Christmas Eve.' : ''}`}
    >
      {(variant === 'primary' || variant === 'horizontal' || variant === 'icon') && <BridgeMark />}
      {variant !== 'icon' && (
        <span className="brand-logo-copy">
          <span className="brand-logo-word">SantaBridge{variant === 'wordmark' && <span className="brand-logo-star" aria-hidden="true">✦</span>}</span>
          {tagline && <span className="brand-logo-tagline">Sharing happiness this Christmas Eve.</span>}
        </span>
      )}
    </span>
  )
}
