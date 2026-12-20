import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { api } from '../app/api.js'
import { useIdentity } from '../app/identity.js'
import { ErrorNote, Notice, PageHead, Panel, Spinner } from '../app/ui.jsx'

const blank = { label: 'Home', recipient_name: '', address_lines: [''], city: '', state: '', postal_code: '', country_code: 'IN', is_default: false }

export default function Addresses() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const identity = useIdentity()
  const setup = searchParams.get('setup') === '1'
  const requestedNext = searchParams.get('next') ?? '/events'
  const next = requestedNext.startsWith('/') && !requestedNext.startsWith('//') ? requestedNext : '/events'
  const [items, setItems] = useState(null)
  const [form, setForm] = useState(blank)
  const [editing, setEditing] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState('')
  const refresh = useCallback(async () => {
    try { setItems(await api.listMyAddresses()); setError(null) } catch (err) { setError(err) }
  }, [])
  useEffect(() => { refresh() }, [refresh])

  const set = (key, value) => setForm((old) => ({ ...old, [key]: value }))
  const edit = (address) => {
    setEditing(address)
    setForm({ label: address.label, recipient_name: address.recipient_name, address_lines: [...address.address_lines], city: address.city, state: address.state, postal_code: address.postal_code, country_code: address.country_code, is_default: address.is_default })
    setNotice('')
  }
  const cancel = () => { setEditing(null); setForm(blank) }
  const submit = async (event) => {
    event.preventDefault()
    setBusy(true); setError(null); setNotice('')
    try {
      const payload = { ...form, address_lines: form.address_lines.map((v) => v.trim()).filter(Boolean) }
      if (editing) await api.updateMyAddress(editing.address_id, { ...payload, expected_version: editing.version })
      else await api.createMyAddress(payload)
      cancel(); setNotice(editing ? 'Address updated. Any older event consent needs to be granted again.' : 'Address saved privately.')
      await refresh()
      if (setup) finishSetup()
    } catch (err) { setError(err) } finally { setBusy(false) }
  }
  const remove = async (address) => {
    if (!window.confirm(`Delete “${address.label}”? If an event still uses it, first revoke that event’s address consent.`)) return
    setBusy(true); setError(null); setNotice('')
    try { await api.deleteMyAddress(address.address_id); setNotice('Address deleted.'); await refresh() } catch (err) { setError(err) } finally { setBusy(false) }
  }
  const updateLine = (index, value) => set('address_lines', form.address_lines.map((line, i) => i === index ? value : line))
  const finishSetup = () => {
    const sub = identity.auth.user?.profile?.sub
    if (sub) {
      const key = `santabridge.address-setup-dismissed:${sub}`
      try { localStorage.setItem(key, '1') } catch { /* Try session storage below. */ }
      try { sessionStorage.setItem(key, '1') } catch { /* Storage may be disabled. */ }
    }
    navigate(next, { replace: true, viewTransition: true })
  }

  return <div className="narrow address-page">
    <PageHead eyebrow="Your private details" title="Saved places"><p>Save a home, work, or hostel address once. You decide event by event whether your assigned Secret Santa may see one.</p></PageHead>
    {notice && <Notice tone="success">{notice}</Notice>}
    <Panel title={editing ? 'Edit this place' : 'Add a place'} kicker="Only you can manage saved addresses">
      <form className="stack" onSubmit={submit}>
        <div className="row-2"><label className="auth-field"><span>Label</span><input value={form.label} onChange={(e) => set('label', e.target.value)} maxLength={40} required placeholder="Home, Work, Hostel" /></label><label className="auth-field"><span>Recipient name</span><input value={form.recipient_name} onChange={(e) => set('recipient_name', e.target.value)} maxLength={120} required /></label></div>
        <div className="auth-field"><span>Address</span>{form.address_lines.map((line, i) => <input key={i} value={line} onChange={(e) => updateLine(i, e.target.value)} required={i === 0} placeholder={i === 0 ? 'Street and building' : 'Apartment, floor (optional)'} />)}<button type="button" className="auth-text-button align-left" onClick={() => set('address_lines', [...form.address_lines, ''])} disabled={form.address_lines.length >= 3}>+ Add address line</button></div>
        <div className="row-2"><label className="auth-field"><span>City</span><input value={form.city} onChange={(e) => set('city', e.target.value)} required /></label><label className="auth-field"><span>State / region</span><input value={form.state} onChange={(e) => set('state', e.target.value)} required /></label></div>
        <div className="row-2"><label className="auth-field"><span>Postal code</span><input value={form.postal_code} onChange={(e) => set('postal_code', e.target.value)} required /></label><label className="auth-field"><span>Country code</span><input value={form.country_code} onChange={(e) => set('country_code', e.target.value.toUpperCase())} required pattern="[A-Z]{2}" maxLength={2} /></label></div>
        <label className="auth-check"><input type="checkbox" checked={form.is_default} onChange={(e) => set('is_default', e.target.checked)} /><span>Make this my default address</span></label>
        <ErrorNote error={error} />
        <div className="btn-row"><button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : editing ? 'Save changes' : 'Save address'}</button>{editing && <button className="btn btn-ghost" type="button" onClick={cancel}>Cancel</button>}</div>
      </form>
    </Panel>
    <Panel title="Your address book" kicker="Stored in your private profile">
      {!items ? <Spinner label="Loading addresses" /> : items.length === 0 ? <p className="muted">No saved places yet. Add one whenever you’re ready.</p> : <ul className="saved-address-list">{items.map((item) => <li key={item.address_id}><div><div className="saved-address-heading"><strong>{item.label}</strong>{item.is_default && <span className="tag">Default</span>}</div><p>{item.recipient_name}<br />{item.address_lines.join(', ')}<br />{item.city}, {item.state} {item.postal_code} · {item.country_code}</p></div><div className="btn-row"><button className="btn btn-ghost btn-sm" onClick={() => edit(item)}>Edit</button><button className="btn btn-danger-ghost btn-sm" disabled={busy} onClick={() => remove(item)}>Delete</button></div></li>)}</ul>}
    </Panel>
    <p className="muted small">Address sharing is off by default. Open an event’s privacy settings to give your current Secret Santa access after reveal.</p>
    {setup ? <div className="btn-row"><button className="btn btn-ghost" type="button" onClick={finishSetup}>I’ll add this later</button></div> : <Link to="/events">Back to your events</Link>}
  </div>
}
