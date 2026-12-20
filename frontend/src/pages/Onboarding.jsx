import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../app/api.js'
import { ErrorNote, Spinner } from '../app/ui.jsx'

export default function Onboarding() {
  const location = useLocation()
  const navigate = useNavigate()
  const [profile, setProfile] = useState(null)
  const [name, setName] = useState(location.state?.name ?? '')
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const next = location.state?.next ?? '/events'

  useEffect(() => {
    let live = true
    api.getMyProfile().then((item) => {
      if (!live) return
      setProfile(item)
      setName((current) => current || item.full_name || '')
      setPhone(item.mobile_number || '')
      if (!item.onboarding_required) navigate(next, { replace: true })
    }).catch((err) => live && setError(err))
    return () => { live = false }
  }, [navigate, next])

  const save = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const mobile = phone.trim().replace(/[\s()-]/g, '')
      await api.saveMyProfile({ full_name: name.trim(), mobile_number: mobile })
      navigate(next, { replace: true })
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  if (!profile && !error) return <div className="center-pad"><Spinner label="Loading your profile" /></div>
  return (
    <main className="onboarding-wrap">
      <div className="onboarding-art"><span className="onboarding-star">✦</span><p className="kicker">A note before the magic</p><h1>Make it yours.</h1><p>Tell your circle how to reach you, and let your Secret Santa know where a little joy can find you.</p><div className="onboard-step"><span>01</span><span>Profile</span><i /><span>02</span><span>Addresses, if you like</span></div></div>
      <form className="onboarding-card" onSubmit={save}>
        <p className="auth-eyebrow">Your SantaBridge profile</p><h2>Welcome to your circle.</h2><p className="muted">Your email is verified by Cognito. Add your name and phone to complete setup. Phone numbers are not verified.</p>
        <label className="auth-field"><span>Full name</span><input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={1} maxLength={120} placeholder="Your full name" /></label>
        <label className="auth-field"><span>Mobile number with country code</span><input autoComplete="tel" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} required pattern="\+[1-9][0-9]{7,14}" placeholder="+91 98765 43210" /><small>For now this is unverified contact information. You choose separately for each event whether members may see it.</small></label>
        <label className="auth-field"><span>Verified email</span><input value={profile?.email ?? ''} readOnly disabled /></label>
        <ErrorNote error={error} />
        <button className="auth-submit" disabled={busy}>{busy ? 'Saving your details…' : 'Save and continue'}</button>
        <p className="auth-security"><span aria-hidden="true">◇</span> Your profile is stored privately and is never shown in an event roster.</p>
      </form>
    </main>
  )
}
