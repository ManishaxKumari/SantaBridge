import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { api } from '../app/api.js'
import { cognitoAuth, safeAuthMessage, signInWithPassword } from '../app/cognito-auth.js'
import { cognitoUserManager } from '../app/cognito.js'
import BrandLogo from '../brand/BrandLogo.jsx'

const passwordHint = 'Use at least 8 characters with uppercase, lowercase, number, and symbol.'
const PENDING_EMAIL = 'santabridge.pending-email'
const PENDING_NAME = 'santabridge.pending-name'
const PENDING_NEXT = 'santabridge.pending-next'
const PENDING_MESSAGE = 'santabridge.pending-message'
const RESEND_COOLDOWN_MS = 30_000

function readStored(key) {
  try { return localStorage.getItem(key) || sessionStorage.getItem(key) || '' } catch { return '' }
}

function storePendingRegistration(username, displayName, next, pendingMessage = '') {
  for (const storage of [localStorage, sessionStorage]) {
    try {
      storage.setItem(PENDING_EMAIL, username)
      storage.setItem(PENDING_NAME, displayName)
      storage.setItem(PENDING_NEXT, next)
      if (pendingMessage) storage.setItem(PENDING_MESSAGE, pendingMessage)
      else storage.removeItem(PENDING_MESSAGE)
    } catch { /* Verification can continue in the current page. */ }
  }
}

function clearPendingRegistration(username) {
  for (const storage of [localStorage, sessionStorage]) {
    try {
      storage.removeItem(PENDING_EMAIL)
      storage.removeItem(PENDING_NAME)
      storage.removeItem(PENDING_NEXT)
      storage.removeItem(PENDING_MESSAGE)
      storage.removeItem(`santabridge.resend-after:${username}`)
    } catch { /* Storage may be unavailable. */ }
  }
}

function resendUntilKey(username) {
  return `santabridge.resend-after:${username.trim().toLowerCase()}`
}

function saveResendCooldown(username, seconds) {
  const until = Date.now() + seconds * 1000
  try { localStorage.setItem(resendUntilKey(username), String(until)) } catch { /* In-page cooldown still applies. */ }
  return seconds
}

function remainingCooldown(username) {
  if (!username) return 0
  try {
    return Math.max(0, Math.ceil((Number(localStorage.getItem(resendUntilKey(username))) - Date.now()) / 1000))
  } catch { return 0 }
}

function errorCode(error) {
  return error?.name ?? error?.code
}

export default function AuthPage({ mode = 'login' }) {
  const navigate = useNavigate()
  const location = useLocation()
  const next = location.state?.next ?? new URLSearchParams(location.search).get('next') ?? readStored(PENDING_NEXT) ?? '/events'
  const safeNext = next.startsWith('/') && !next.startsWith('//') ? next : '/events'
  const [email, setEmail] = useState(location.state?.email ?? readStored(PENDING_EMAIL))
  const [name, setName] = useState(location.state?.name ?? readStored(PENDING_NAME))
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [code, setCode] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [stage, setStage] = useState('request')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState(location.state?.message || readStored(PENDING_MESSAGE) || (location.state?.verified ? 'Email verified. Sign in to finish setting up your profile.' : ''))
  const [resendRemaining, setResendRemaining] = useState(() => remainingCooldown(location.state?.email ?? readStored(PENDING_EMAIL)))

  useEffect(() => {
    if (mode !== 'verify' || !email) return undefined
    const update = () => setResendRemaining(remainingCooldown(email))
    update()
    const timer = window.setInterval(update, 1000)
    return () => window.clearInterval(timer)
  }, [email, mode])

  const run = async (action) => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action()
    } catch (err) {
      setError(safeAuthMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const submit = (event) => {
    event.preventDefault()
    if (mode === 'signup') {
      if (password !== confirmPassword) return setError('The passwords do not match.')
      return run(async () => {
        const username = email.trim().toLowerCase()
        const displayName = name.trim()
        try {
          await cognitoAuth.signUp({ username, password, options: { userAttributes: { email: username, name: displayName } } })
        } catch (err) {
          if (errorCode(err) !== 'UsernameExistsException') throw err
          const recoveryMessage = 'If this email still needs verification, you can request a new code. If it is already verified, sign in instead.'
          storePendingRegistration(username, displayName, safeNext, recoveryMessage)
          setMessage(recoveryMessage)
          navigate('/verify-email', { viewTransition: true, state: { email: username, name: displayName, next: safeNext, message: recoveryMessage } })
          return
        }
        storePendingRegistration(username, displayName, safeNext)
        setResendRemaining(saveResendCooldown(username, 30))
        navigate('/verify-email', { viewTransition: true, state: { email: username, name: displayName, next: safeNext } })
      })
    }
    if (mode === 'verify') {
      return run(async () => {
        const username = email.trim().toLowerCase()
        await cognitoAuth.confirmSignUp({ username, confirmationCode: code.trim() })
        clearPendingRegistration(username)
        navigate(`/login${safeNext !== '/events' ? `?next=${encodeURIComponent(safeNext)}` : ''}`, { replace: true, viewTransition: true, state: { email: username, next: safeNext, verified: true } })
      })
    }
    if (mode === 'forgot') {
      return run(async () => {
        const username = email.trim().toLowerCase()
        if (stage === 'request') {
          await cognitoAuth.resetPassword({ username })
          setStage('confirm')
          setMessage('A password reset code was sent to your verified email address.')
        } else {
          await cognitoAuth.confirmResetPassword({ username, confirmationCode: code.trim(), newPassword })
          setMessage('Password updated. You can now sign in.')
          setStage('done')
        }
      })
    }
    return run(async () => {
      const username = email.trim().toLowerCase()
      let user
      try {
        user = await signInWithPassword(username, password)
      } catch (err) {
        if (errorCode(err) !== 'UserNotConfirmedException') throw err
        const recoveryMessage = 'If this email needs verification, request a new code to continue. Otherwise, return to sign in.'
        storePendingRegistration(username, '', safeNext, recoveryMessage)
        setMessage(recoveryMessage)
        navigate('/verify-email', { replace: true, viewTransition: true, state: { email: username, next: safeNext, message: recoveryMessage } })
        return
      }
      const profile = await api.getMyProfile()
      navigate(profile.onboarding_required ? '/onboarding' : safeNext, { replace: true, viewTransition: true, state: { next: safeNext, name: user.profile.name } })
    })
  }

  const resend = () => {
    if (busy || resendRemaining > 0 || !email.trim()) return
    return run(async () => {
      const username = email.trim().toLowerCase()
      try {
        await cognitoAuth.resendSignUpCode({ username })
      } catch (err) {
        if (['TooManyRequestsException', 'LimitExceededException'].includes(errorCode(err))) {
          setResendRemaining(saveResendCooldown(username, 60))
        }
        throw err
      }
      setResendRemaining(saveResendCooldown(username, RESEND_COOLDOWN_MS / 1000))
      setMessage('If this email is eligible for verification, a fresh code has been sent.')
    })
  }

  const hostedSignIn = () => run(() => cognitoUserManager.signinRedirect({ state: { next: safeNext } }))
  const title = mode === 'signup' ? 'Create your account' : mode === 'verify' ? 'Check your email' : mode === 'forgot' ? 'Reset your password' : 'Welcome back'
  const subtitle = mode === "signup" ? "Create an account and bring your favourite people together." : mode === "verify" ? "Enter the code sent to " + (email || "your email address") + "." : mode === "forgot" ? "We will send a password reset code to your verified email." : "Sign in to pick up where your circle left off."

  return (
    <main className="auth-page">
      <section className="auth-story" aria-label="SantaBridge introduction">
        <Link to="/" className="auth-brand"><BrandLogo variant="horizontal" showTagline /></Link>
        <div className="auth-story-copy">
          <p className="auth-eyebrow">Sharing happiness this Christmas Eve.</p>
          <h1>Bring your favourite<br />people together.</h1>
          <p className="auth-story-lede">Make room for thoughtful gifts, shared moments, and a Christmas exchange everyone can enjoy.</p>
          <ul className="auth-promises">
            <li><span>01</span> Invite your favourite people</li>
            <li><span>02</span> Share gift ideas and preferences</li>
            <li><span>03</span> Keep each assignment private</li>
          </ul>
        </div>
        <p className="auth-story-foot">Thoughtful gifting. Effortless planning.</p>
        <div className="auth-spark auth-spark-one" aria-hidden="true">✧</div>
        <div className="auth-spark auth-spark-two" aria-hidden="true">✳</div>
      </section>

      <section className="auth-card-wrap">
        <div className="auth-card">
          <div className="auth-card-top"><BrandLogo variant="wordmark" showTagline /></div>
          <header className="auth-heading"><p className="auth-eyebrow">{mode === 'verify' ? 'Email verification' : mode === 'forgot' ? 'Account help' : mode === 'signup' ? 'Start your exchange' : 'Welcome back'}</p><h2>{title}</h2><p>{subtitle}</p></header>
          <form onSubmit={submit} className="auth-form">
            {mode === 'signup' && <label className="auth-field"><span>Full name</span><input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="How should we call you?" required maxLength={120} /></label>}
            {(mode !== 'verify' || !email) && <label className="auth-field"><span>Email address</span><input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required /></label>}
            {mode === 'verify' && <label className="auth-field"><span>Verification code</span><input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Enter the code from your email" required /></label>}
            {mode === 'login' && <label className="auth-field"><span>Password</span><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" required /></label>}
            {mode === 'signup' && <>
              <label className="auth-field"><span>Password</span><input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Create a password" required minLength={8} /><small>{passwordHint}</small></label>
              <label className="auth-field"><span>Confirm password</span><input type="password" autoComplete="new-password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Enter it once more" required /></label>
            </>}
            {mode === 'forgot' && stage === 'confirm' && <>
              <label className="auth-field"><span>Email code</span><input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Enter the code from your email" required /></label>
              <label className="auth-field"><span>New password</span><input type="password" autoComplete="new-password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="Choose a new password" required minLength={8} /><small>{passwordHint}</small></label>
            </>}
            {error && <p className="auth-alert" role="alert">{error}</p>}
            {message && <p className="auth-success" role="status">{message}</p>}
            <button className="auth-submit" disabled={busy || (mode === 'forgot' && stage === 'done')}>
              {busy ? <><span className="auth-spinner" /> Just a moment…</> : mode === 'signup' ? 'Create account' : mode === 'verify' ? 'Verify email' : mode === 'forgot' ? stage === 'request' ? 'Send reset code' : 'Update password' : 'Sign in'}
            </button>
          </form>
          {mode === "verify" && <button type="button" className="auth-text-button" onClick={resend} disabled={busy || resendRemaining > 0 || !email.trim()}>{busy ? "Sending code..." : resendRemaining > 0 ? "Resend available in " + resendRemaining + "s" : "Did not receive the code? Send another"}</button>}
          {mode === 'login' && <div className="auth-divider"><span>or</span></div>}
          {mode === 'login' && <button className="auth-secondary" type="button" onClick={hostedSignIn} disabled={busy}>Continue with secure hosted sign in</button>}
          <footer className="auth-footer">
            {mode === 'login' && <><Link to={`/forgot-password${safeNext !== '/events' ? `?next=${encodeURIComponent(safeNext)}` : ''}`}>Forgot password?</Link><p>New to SantaBridge? <Link to={`/signup${safeNext !== '/events' ? `?next=${encodeURIComponent(safeNext)}` : ''}`}>Create an account</Link></p></>}
            {mode === 'signup' && <p>Already have an account? <Link to={`/login${safeNext !== '/events' ? `?next=${encodeURIComponent(safeNext)}` : ''}`}>Sign in</Link></p>}
            {mode === "verify" && <><p><Link to="/login">Already verified? Sign in</Link></p><p>Wrong email? <Link to="/signup">Use another email</Link></p></>}
            {mode === 'forgot' && <p><Link to={`/login${safeNext !== '/events' ? `?next=${encodeURIComponent(safeNext)}` : ''}`}>Back to sign in</Link></p>}
          </footer>
          <p className="auth-security"><span aria-hidden="true">◇</span> Your sign-in details stay protected.</p>
        </div>
      </section>
    </main>
  )
}
