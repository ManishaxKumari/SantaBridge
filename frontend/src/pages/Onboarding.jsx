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
      if (!item.onboarding_required) navigate(next, { replace: true, viewTransition: true })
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
      navigate(`/account/addresses?setup=1&next=${encodeURIComponent(next)}`, { replace: true, viewTransition: true })
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  if (!profile && !error) return <div className="center-pad"><Spinner label="Loading your profile" /></div>
  return (
    <main className="onboarding-wrap">
      <div className="onboarding-art"><span className="onboarding-star">✦</span><p className="kicker">Make yourself at home</p><h1>Let’s get to know you.</h1><p>Add your name and phone number so your circle can recognize you. You can choose what to share in each exchange.</p><div className="onboard-step"><span>01</span><span>Your profile</span><i /><span>02</span><span>Saved places, if you like</span></div></div>
      <form className="onboarding-card" onSubmit={save}>
        <p className="auth-eyebrow">Your SantaBridge profile</p><h2>Welcome to your circle.</h2><p className="muted">Add your name and phone number to finish setting up your profile. Your phone number is not verified, and sharing it is always your choice.</p>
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
