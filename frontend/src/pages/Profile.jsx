import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from 'react-oidc-context'
import { ErrorNote, PageHead, Panel } from '../app/ui.jsx'

export default function Profile() {
  const auth = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const next = params.get('next')
  const safeNext = next && next.startsWith('/') && !next.startsWith('//') ? next : '/events'
  const [error, setError] = useState(null)

  useEffect(() => {
    if (auth.isAuthenticated) navigate(safeNext, { replace: true })
  }, [auth.isAuthenticated, navigate, safeNext])

  const signIn = async () => {
    setError(null)
    try {
      sessionStorage.setItem('santabridge.login-next', safeNext)
      await auth.signinRedirect()
    } catch {
      setError({ message: 'Could not open Cognito sign-in. Check the frontend configuration and try again.' })
    }
  }

  return (
    <div className="narrow">
      <PageHead eyebrow="Welcome back" title="Sign in">
        <p>Sign in with your email address and password. Create an account or reset your password on Amazon Cognito.</p>
      </PageHead>
      <Panel className="stack">
        <ErrorNote error={error ?? (auth.error ? { message: 'Cognito could not complete sign-in. Check the callback settings and try again.' } : null)} />
        {auth.isLoading ? <p>Checking your sign-in...</p> : (
          <button className="btn btn-primary" onClick={signIn} disabled={auth.isLoading}>
            Continue to secure sign in
          </button>
        )}
        <p className="small muted">Cognito handles account registration, email verification, password sign-in, and password recovery. Your password stays on Cognito.</p>
      </Panel>
      <p><Link to="/">Back home</Link></p>
    </div>
  )
}
