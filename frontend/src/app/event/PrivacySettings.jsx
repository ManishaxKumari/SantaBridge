import { useCallback, useEffect, useState } from 'react'
import { TransitionLink as Link } from '../TransitionLink.jsx'
import { api } from '../api.js'
import { ErrorNote, Notice, Panel, Spinner } from '../ui.jsx'

export default function PrivacySettings({ eventId, setupMode = false, onSaved, onSkip }) {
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
      setPrivacy(consent)
      setPhone(consent.share_phone)
      setShareAddress(consent.share_address)
      setAddresses(ownAddresses)
      setAddressId(consent.selected_address_id ?? ownAddresses.find((address) => address.is_default)?.address_id ?? '')
      setError(null)
    } catch (err) { setError(err) }
  }, [eventId])

  useEffect(() => { refresh() }, [refresh])

  const save = async () => {
    if (!privacy) return
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      const result = await api.saveMyEventPrivacy(eventId, {
        share_phone: phone,
        share_address: shareAddress,
        selected_address_id: shareAddress ? addressId : null,
        expected_revision: privacy.revision,
      })
      setPrivacy(result)
      setPhone(result.share_phone)
      setShareAddress(result.share_address)
      setAddressId(result.selected_address_id ?? '')
      setSaved(true)
      onSaved?.(result)
    } catch (err) { setError(err) } finally { setBusy(false) }
  }

  return <Panel title={setupMode ? 'Choose what to share' : 'Your privacy, your call'} kicker="For this exchange">
    {!privacy && !error ? <Spinner label="Loading your privacy choices" /> : <div className="privacy-form">
      <p className="muted">No is selected by default. Each choice applies only to this event and can be changed later.</p>
      <fieldset className="privacy-question">
        <legend>May active event participants see your phone number?</legend>
        <p>Your number is unverified contact information. The organizer gets no special access.</p>
        <div className="privacy-options">
          <label><input type="radio" name={`phone-${eventId}`} checked={phone} onChange={() => setPhone(true)} />Yes, share my phone</label>
          <label><input type="radio" name={`phone-${eventId}`} checked={!phone} onChange={() => setPhone(false)} />No, keep it private</label>
        </div>
      </fieldset>
      <fieldset className="privacy-question">
        <legend>Would you like to share an address with your Secret Santa?</legend>
        <p>Only your current assigned giver can see the selected address after the draw is revealed.</p>
        <div className="privacy-options">
          <label><input type="radio" name={`address-${eventId}`} checked={shareAddress} onChange={() => setShareAddress(true)} />Yes, share an address</label>
          <label><input type="radio" name={`address-${eventId}`} checked={!shareAddress} onChange={() => setShareAddress(false)} />No, keep it private</label>
        </div>
      </fieldset>
      {shareAddress && (addresses.length ? <label className="field" htmlFor={`privacy-address-${eventId}`}><span>Choose the address for this event</span><select id={`privacy-address-${eventId}`} value={addressId} onChange={(event) => setAddressId(event.target.value)} required><option value="" disabled>Select a saved place</option>{addresses.map((address) => <option key={address.address_id} value={address.address_id}>{address.label} · {address.city}</option>)}</select></label> : <Notice tone="gold">Save a place in <Link to="/account/addresses">your address book</Link> before enabling address sharing.</Notice>)}
      <ErrorNote error={error} onRetry={refresh} />
      {saved && <Notice tone="success">Your choices are saved for this event.</Notice>}
      <button className="btn btn-primary" onClick={save} disabled={busy || !privacy || (shareAddress && (!addressId || !addresses.length))}>{busy ? 'Saving choices…' : 'Save privacy choices'}</button>
      {setupMode && <button className="btn btn-ghost" type="button" onClick={onSkip} disabled={busy}>Keep both private for now</button>}
    </div>}
  </Panel>
}
