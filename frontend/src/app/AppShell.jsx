import { useEffect, useRef, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { TransitionLink as Link, TransitionNavLink as NavLink } from './TransitionLink.jsx'
import { AnimatePresence, motion } from 'framer-motion'
import { api } from './api.js'
import { activeProfile, useIdentity } from './identity.js'
import BrandLogo from '../brand/BrandLogo.jsx'

function ProfileMenu() {
  const s = useIdentity()
  const me = activeProfile(s)
  const [open, setOpen] = useState(false)
  const ref = useRef()
  const triggerRef = useRef()
  const location = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false)
    const onKey = (e) => {
      if (e.key === 'Escape' && open) {
        setOpen(false)
        triggerRef.current?.focus()
      }
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])
  useEffect(() => {
    setOpen(false)
  }, [location.pathname])

  if (!me)
    return (
      <Link className="btn btn-ghost btn-sm" to={`/login?next=${encodeURIComponent(location.pathname)}`}>
        Sign in
      </Link>
    )

  return (
    <div className="profile-menu" ref={ref}>
      <button
        ref={triggerRef}
        className="profile-trigger"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
      >
        <span className="avatar" aria-hidden="true">
          {me.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="sr-only">Signed in as</span>{' '}
        <span className="profile-name">{me.name}</span>
        <span aria-hidden="true" className="chev">
          ▾
        </span>
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            className="menu"
            role="menu"
            initial={{ opacity: 0, y: -6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -6 }}
            transition={{ duration: 0.18 }}
          >
            <p className="menu-label">Signed in</p>
            <p className="menu-user">{me.name}</p>
            <Link className="menu-item" role="menuitem" to="/account/addresses">Saved addresses</Link>
            <hr />
            <button className="menu-item" role="menuitem" onClick={async () => { const { redirectCognitoLogout } = await import('./cognito-auth.js'); await redirectCognitoLogout() }}>
              Sign out
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function AppShell() {
  const location = useLocation()
  const navigate = useNavigate()
  const identity = useIdentity()
  const [apiIdentity, setApiIdentity] = useState(null)
  useEffect(() => {
    if (!identity.auth.isAuthenticated) {
      setApiIdentity(null)
      return
    }
    let current = true
    const expectedSub = identity.auth.user?.profile?.sub
    Promise.all([api.myIdentity(), api.getMyProfile()])
      .then(async ([result, profile]) => {
        if (!current) return
        setApiIdentity({ ok: result.sub === expectedSub })
        if (profile.onboarding_required && location.pathname !== '/onboarding') {
          navigate('/onboarding', { replace: true, viewTransition: true, state: { next: `${location.pathname}${location.search}${location.hash}`, name: identity.auth.user?.profile?.name ?? '' } })
          return
        }
        const addressPromptKey = `santabridge.address-setup-dismissed:${expectedSub}`
        let addressPromptDismissed = false
        try { addressPromptDismissed = localStorage.getItem(addressPromptKey) === '1' } catch { /* Storage may be disabled. */ }
        if (!addressPromptDismissed) {
          try { addressPromptDismissed = sessionStorage.getItem(addressPromptKey) === '1' } catch { /* Storage may be disabled. */ }
        }
        if (!profile.onboarding_required && location.pathname !== '/onboarding' && location.pathname !== '/account/addresses' && !addressPromptDismissed) {
          try {
            const addresses = await api.listMyAddresses()
            if (!current) return
            if (addresses.length === 0) {
              const next = `${location.pathname}${location.search}${location.hash}`
              navigate(`/account/addresses?setup=1&next=${encodeURIComponent(next)}`, { replace: true, viewTransition: true })
              return
            }
          } catch { /* Address management stays available if its service is temporarily unavailable. */ }
        }
      })
      .catch(() => current && setApiIdentity({ ok: false }))
    return () => { current = false }
  }, [identity.auth.isAuthenticated, identity.auth.user?.profile?.sub, location.hash, location.pathname, location.search, navigate])
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])
  return (
    <div className="app">
      <div className="app-bg" aria-hidden="true" />
      <header className="app-nav">
        <Link to="/" className="brand app-brand" aria-label="SantaBridge home">
          <span className="app-brand-wide"><BrandLogo variant="horizontal" /></span>
          <span className="app-brand-compact"><BrandLogo variant="icon" /></span>
        </Link>
        <nav className="app-links" aria-label="App">
          <NavLink to="/events" end>
            My events
          </NavLink>
          <NavLink to="/create">New event</NavLink>
          <NavLink to="/join">Join</NavLink>
        </nav>
        <ProfileMenu />
      </header>
      <main className="app-main">
        <Outlet />
      </main>
      <footer className="app-foot">
        {!identity.auth.isAuthenticated ? 'Sign in to manage your exchanges.' :
          apiIdentity?.ok ? 'Your account is ready.' :
            apiIdentity ? 'We couldn’t connect to your account. Refresh the page or sign in again.' :
              'Checking your account…'}
      </footer>
    </div>
  )
}
