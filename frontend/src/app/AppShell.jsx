import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { activeProfile, switchProfile, useIdentity } from './identity.js'

function ProfileMenu() {
  const s = useIdentity()
  const me = activeProfile(s)
  const [open, setOpen] = useState(false)
  const ref = useRef()
  const navigate = useNavigate()
  const location = useLocation()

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
        aria-label={`Acting as ${me.name}. Switch person`}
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
            <p className="menu-label">Acting as</p>
            {s.profiles.map((p) => (
              <button
                key={p.userId}
                role="menuitemradio"
                aria-checked={p.userId === me.userId}
                className={`menu-item ${p.userId === me.userId ? 'is-current' : ''}`}
                onClick={() => {
                  switchProfile(p.userId)
                  setOpen(false)
                }}
              >
                <span className="avatar avatar-sm" aria-hidden="true">
                  {p.name.slice(0, 1).toUpperCase()}
                </span>
                {p.name}
              </button>
            ))}
            <hr />
            <button className="menu-item" role="menuitem" onClick={() => navigate(`/login?next=${encodeURIComponent(location.pathname)}`)}>
              + Add or manage people
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export default function AppShell() {
  const location = useLocation()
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
        Development preview: people are stored in this browser and the server trusts them. Real sign-in (Cognito) comes
        next.
      </footer>
    </div>
  )
}
