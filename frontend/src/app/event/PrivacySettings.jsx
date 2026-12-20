import { useCallback, useEffect, useState } from 'react'
import { TransitionLink as Link } from '../TransitionLink.jsx'
import { api } from '../api.js'
import { ErrorNote, Notice, Panel, Spinner } from '../ui.jsx'

export default function PrivacySettings({ eventId }) {
  const [privacy, setPrivacy] = useState(null)
  const [addresses, setAddresses] = useState([])
  const [phone, setPhone] = useState(false)
  const [shareAddress, setShareAddress] = useState(false)
  const [addressId, setAddressId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [saved, setSaved] = useState(false)
  const refresh = useCallback(async () => {
    try {
      const [consent, ownAddresses] = await Promise.all([api.getMyEventPrivacy(eventId), api.listMyAddresses()])
      setPrivacy(consent); setPhone(consent.share_phone); setShareAddress(consent.share_address)
      setAddresses(ownAddresses); setAddressId(consent.selected_address_id ?? ownAddresses.find((a) => a.is_default)?.address_id ?? '')
      setError(null)
    } catch (err) { setError(err) }
  }, [eventId])
  useEffect(() => { refresh() }, [refresh])
  const save = async () => {
    if (!privacy) return
    setBusy(true); setError(null); setSaved(false)
    try {
      const result = await api.saveMyEventPrivacy(eventId, { share_phone: phone, share_address: shareAddress, selected_address_id: shareAddress ? addressId : null, expected_revision: privacy.revision })
      setPrivacy(result); setPhone(result.share_phone); setShareAddress(result.share_address); setAddressId(result.selected_address_id ?? ''); setSaved(true)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }
  return <Panel title="Your privacy, your call" kicker="For this exchange">
    {!privacy && !error ? <Spinner label="Loading your privacy choices" /> : <div className="privacy-form">
      <p className="muted">Both choices start off. They apply only to this event and can be changed any time.</p>
      <label className="privacy-choice"><span className="privacy-choice-copy"><strong>Let event members see my phone</strong><small>Your number is unverified contact information. Active members can view it from your member profile. The organizer gets no special access.</small></span><input className="privacy-toggle" type="checkbox" checked={phone} onChange={(e) => setPhone(e.target.checked)} aria-label="Share my phone with active members of this event" /></label>
      <label className="privacy-choice"><span className="privacy-choice-copy"><strong>Share a delivery address with my Secret Santa</strong><small>Only the person currently assigned to you can see it after the draw is revealed.</small></span><input className="privacy-toggle" type="checkbox" checked={shareAddress} onChange={(e) => setShareAddress(e.target.checked)} aria-label="Share an address with my assigned Secret Santa" /></label>
      {shareAddress && (addresses.length ? <label className="auth-field"><span>Choose the address for this event</span><select value={addressId} onChange={(e) => setAddressId(e.target.value)} required><option value="" disabled>Select a saved place</option>{addresses.map((a) => <option key={a.address_id} value={a.address_id}>{a.label} · {a.city}</option>)}</select></label> : <Notice tone="gold">Save a place in <Link to="/account/addresses">your address book</Link> before enabling address sharing.</Notice>)}
      <ErrorNote error={error} onRetry={refresh} />
      {saved && <Notice tone="success">Your choices are saved for this event.</Notice>}
      <button className="btn btn-primary" onClick={save} disabled={busy || !privacy || (shareAddress && (!addressId || !addresses.length))}>{busy ? 'Saving choices…' : 'Save privacy choices'}</button>
    </div>}
  </Panel>
}
