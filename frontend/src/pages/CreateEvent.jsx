import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { api } from '../app/api.js'
import { activeProfile, useIdentity } from '../app/identity.js'
import { ErrorNote, Field, PageHead, Panel } from '../app/ui.jsx'

const CURRENCIES = ['INR', 'USD', 'EUR', 'GBP', 'CAD', 'AUD', 'SGD', 'AED', 'JPY']

/** yyyy-MM-ddTHH:mm in local time, for <input type="datetime-local">. */
function toLocalInput(d) {
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}
const inDays = (n) => {
  const d = new Date(Date.now() + n * 86400e3)
  d.setHours(20, 0, 0, 0)
  return toLocalInput(d)
}

export default function CreateEvent() {
  const s = useIdentity()
  const me = activeProfile(s)
  const navigate = useNavigate()
  const [form, setForm] = useState({
    name: 'Christmas Exchange',
    amount: '1500',
    currency: 'INR',
    joinDeadline: inDays(7),
    wishlistDeadline: inDays(14),
  })
  const [errors, setErrors] = useState({})
  const [apiError, setApiError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => (setForm((f) => ({ ...f, [k]: e.target.value })), setErrors((x) => ({ ...x, [k]: null })))

  const validate = () => {
    const e = {}
    if (!form.name.trim()) e.name = 'Give your exchange a name.'
    const amt = Number(form.amount)
    if (!(amt > 0)) e.amount = 'Budget must be more than zero.'
    else if (!/^\d+(\.\d{1,2})?$/.test(form.amount.trim())) e.amount = 'Use at most two decimal places.'
    const j = new Date(form.joinDeadline)
    const w = new Date(form.wishlistDeadline)
    if (Number.isNaN(+j)) e.joinDeadline = 'Pick a date and time.'
    else if (j <= new Date()) e.joinDeadline = 'The join deadline should be in the future.'
    if (Number.isNaN(+w)) e.wishlistDeadline = 'Pick a date and time.'
    else if (!Number.isNaN(+j) && w < j) e.wishlistDeadline = 'Wishlists can’t close before joining does.'
    setErrors(e)
    return Object.keys(e).length === 0
  }

  const submit = async (e) => {
    e.preventDefault()
    setApiError(null)
    if (!validate()) return
    setBusy(true)
    let event
    try {
      event = await api.createEvent({
        name: form.name.trim(),
        budget: { amount: form.amount.trim(), currency: form.currency },
        join_deadline: new Date(form.joinDeadline).toISOString(),
        wishlist_deadline: new Date(form.wishlistDeadline).toISOString(),
      })
    } catch (err) {
      setApiError(err)
      setBusy(false)
      return
    }
    navigate(`/events/${event.event_id}?welcome=1`, { viewTransition: true })
  }

  if (!me) return <div className="narrow"><PageHead eyebrow="New exchange" title="Sign in first" /><Panel><p>Sign in with your email before creating an event.</p><Link className="btn btn-primary" to={`/login?next=${encodeURIComponent('/create')}`}>Continue to sign in</Link></Panel></div>

  return (
    <div className="narrow">
      <PageHead eyebrow="A Christmas exchange" title="Bring your people together">
        <p>Choose a budget and dates. You can invite your friends when you’re ready.</p>
      </PageHead>
      <Panel>
        <form className="stack" onSubmit={submit} noValidate>
          <Field label="Event name" id="ev-name" error={errors.name}>
            <input id="ev-name" maxLength={120} value={form.name} onChange={set('name')} />
          </Field>
          <div className="row-2">
            <Field label="Gift budget" id="amount" error={errors.amount} hint="Per person, roughly.">
              <div className="input-group">
                <select aria-label="Currency" value={form.currency} onChange={set('currency')}>
                  {CURRENCIES.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
                <input id="amount" inputMode="decimal" value={form.amount} onChange={set('amount')} />
              </div>
            </Field>
            <div />
          </div>
          <div className="row-2">
            <Field label="Joining closes" id="join-dl" error={errors.joinDeadline}>
              <input id="join-dl" type="datetime-local" value={form.joinDeadline} onChange={set('joinDeadline')} />
            </Field>
            <Field label="Wishlists close" id="wish-dl" error={errors.wishlistDeadline}>
              <input id="wish-dl" type="datetime-local" value={form.wishlistDeadline} onChange={set('wishlistDeadline')} />
            </Field>
          </div>
          <ErrorNote error={apiError} />
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? 'Creating…' : 'Create event'}
          </button>
        </form>
      </Panel>
    </div>
  )
}
