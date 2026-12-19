import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { api } from './api.js'
import { activeProfile, useIdentity } from './identity.js'

function ProfileMenu() {
  const s = useIdentity()
  const me = activeProfile(s)
  const [open, setOpen] = useState(false)
  const ref = useRef()
  const location = useLocation()
  const auth = s.auth

  useEffect(() => {
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false)
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [])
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
        className="profile-trigger"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`Signed in as ${me.name}`}
      >
        <span className="avatar" aria-hidden="true">
          {me.name.slice(0, 1).toUpperCase()}
        </span>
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
            <p className="menu-item">{me.name}</p>
            <hr />
            <button className="menu-item" role="menuitem" onClick={() => auth.signoutRedirect()}>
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
  const identity = useIdentity()
  const [apiIdentity, setApiIdentity] = useState(null)
  useEffect(() => {
    if (!identity.auth.isAuthenticated) {
      setApiIdentity(null)
      return
    }
    let current = true
    const expectedSub = identity.auth.user?.profile?.sub
    api.myIdentity()
      .then((result) => current && setApiIdentity({ ok: result.sub === expectedSub }))
      .catch(() => current && setApiIdentity({ ok: false }))
    return () => { current = false }
  }, [identity.auth.isAuthenticated, identity.auth.user?.profile?.sub])
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])
  return (
    <div className="app">
      <div className="app-bg" aria-hidden="true" />
      <header className="app-nav">
        <Link to="/" className="brand">
          Secret Santa, <em>Sorted</em>
          <sup>✶</sup>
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
        {!identity.auth.isAuthenticated ? 'Sign in with Amazon Cognito to use protected features.' :
          apiIdentity?.ok ? 'Cognito sign-in and FastAPI access-token verification are active.' :
            apiIdentity ? 'Cognito sign-in succeeded, but the backend could not verify this session.' :
              'Checking the signed-in session with FastAPI…'}
      </footer>
    </div>
  )
}
