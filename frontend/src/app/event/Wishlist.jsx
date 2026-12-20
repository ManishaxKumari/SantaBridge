import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { api } from '../api.js'
import { ErrorNote, Panel, Spinner, money, relative, when } from '../ui.jsx'

const blank = () => ({
  key: crypto.randomUUID(),
  product_name: '',
  description: '',
  estimated_price: '',
  max_preferred_price: '',
  product_url: '',
})

const fromSaved = (item) => ({
  key: item.item_id,
  product_name: item.product_name,
  description: item.description ?? '',
  estimated_price: item.estimated_price == null ? '' : String(item.estimated_price),
  max_preferred_price: item.max_preferred_price == null ? '' : String(item.max_preferred_price),
  product_url: item.product_url ?? '',
})

function validOptionalPrice(value) {
  return !value.trim() || (Number(value) > 0 && /^\d+(\.\d{1,2})?$/.test(value.trim()))
}

function budgetSearchUrl(query, maxPrice) {
  const url = new URL('https://www.amazon.in/s')
  url.searchParams.set('k', query)
  url.searchParams.set('rh', `p_36:0-${Math.floor(maxPrice * 100)}`)
  return url.toString()
}

export default function Wishlist({ event, userId }) {
  const [items, setItems] = useState(null)
  const [saved, setSaved] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [error, setError] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [flash, setFlash] = useState(false)

  const closed = event.status !== 'open' || new Date(event.wishlist_deadline) < new Date()
  const currency = event.budget.currency
  const budget = Number(event.budget.amount)

  const load = () => {
    setLoadError(null)
    api.getWishlist(event.event_id, userId)
      .then((wishlist) => {
        setSaved(wishlist)
        setItems(wishlist.items.map(fromSaved))
      })
      .catch(setLoadError)
  }
  useEffect(load, [event.event_id, userId])

  const update = (key, field, value) => {
    setItems((list) => list.map((item) => item.key === key ? { ...item, [field]: value } : item))
    setFieldErrors((current) => ({ ...current, [`${key}.${field}`]: null }))
  }

  const save = async (e) => {
    e.preventDefault()
    setError(null)
    const fieldErrorsNext = {}
    const rows = items.filter((item) => item.product_name.trim() || item.estimated_price.trim() || item.max_preferred_price.trim() || item.description.trim() || item.product_url.trim())
    rows.forEach((item) => {
      if (!item.product_name.trim()) fieldErrorsNext[`${item.key}.product_name`] = 'Add a title for this gift idea.'
      if (!validOptionalPrice(item.estimated_price)) fieldErrorsNext[`${item.key}.estimated_price`] = 'Enter a positive amount, or leave this blank.'
      if (!validOptionalPrice(item.max_preferred_price)) fieldErrorsNext[`${item.key}.max_preferred_price`] = 'Enter a positive amount, or leave this blank.'
    })
    setFieldErrors(fieldErrorsNext)
    if (Object.keys(fieldErrorsNext).length) return

    setBusy(true)
    try {
      const wishlist = await api.saveWishlist(event.event_id, userId, rows.map((item) => ({
        product_name: item.product_name.trim(),
        description: item.description.trim() || null,
        estimated_price: item.estimated_price.trim() || null,
        max_preferred_price: item.max_preferred_price.trim() || null,
        product_url: item.product_url.trim() || null,
      })))
      setSaved(wishlist)
      setItems(wishlist.items.map(fromSaved))
      setFlash(true)
      setTimeout(() => setFlash(false), 2200)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel
      kicker="A little thought goes a long way"
      title="Your wishlist"
      action={!closed && <span className="muted small">Closes {relative(event.wishlist_deadline)}</span>}
    >
      {loadError && <ErrorNote error={loadError} onRetry={load} />}
      {!items && !loadError && <Spinner />}
      {items && closed && (
        <>
          {saved?.items.length ? <ul className="wish-readonly">
            {saved.items.map((item) => <li key={item.item_id}>
              {item.image_url && <img className="wish-product-image" src={item.image_url} alt="" loading="lazy" />}
              <span className="grow wish-readonly-copy">
                <strong>{item.product_name}</strong>
                {item.description && <span className="muted">{item.description}</span>}
                {item.max_preferred_price != null && <span className="muted small">Preferred maximum: {money(item.max_preferred_price, item.currency)}</span>}
                {item.product_url && <a href={item.product_url} target="_blank" rel="noreferrer noopener">View selected Amazon item ↗</a>}
              </span>
              {item.estimated_price != null && <span>{money(item.estimated_price, item.currency)}</span>}
            </li>)}
          </ul> : <p className="muted">You didn’t add any wishes. Your Santa will have to improvise.</p>}
          <p className="muted small">{event.status !== 'open' ? 'Wishlists lock once names are drawn.' : `Wishlists closed ${when(event.wishlist_deadline)}.`}</p>
        </>
      )}
      {items && !closed && (
        <form onSubmit={save} noValidate>
          {items.length === 0 && <p className="muted">Add just a title, or include details and a price to guide your Santa.</p>}
          <ul className="wish-list">
            <AnimatePresence initial={false}>
              {items.map((item, index) => {
                const searchCap = item.max_preferred_price.trim() ? Math.min(budget, Number(item.max_preferred_price)) : budget
                const estimateOver = item.estimated_price.trim() && Number(item.estimated_price) > budget
                return <motion.li
                  key={item.key}
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="wish-item"
                >
                  <span className="wish-n">{String(index + 1).padStart(2, '0')}</span>
                  <div className="wish-fields">
                    <input aria-label={`Gift ${index + 1} title`} placeholder="Gift title, e.g. Wool scarf" maxLength={160} value={item.product_name} onChange={(e) => update(item.key, 'product_name', e.target.value)} aria-invalid={!!fieldErrors[`${item.key}.product_name`]} />
                    <div className="input-group">
                      <span className="input-affix">{currency}</span>
                      <input aria-label={`Gift ${index + 1} estimated price`} inputMode="decimal" placeholder="Estimated price (optional)" value={item.estimated_price} onChange={(e) => update(item.key, 'estimated_price', e.target.value)} aria-invalid={!!fieldErrors[`${item.key}.estimated_price`]} />
                    </div>
                    <div className="input-group">
                      <span className="input-affix">Max</span>
                      <input aria-label={`Gift ${index + 1} maximum preferred price`} inputMode="decimal" placeholder="Preferred maximum (optional)" value={item.max_preferred_price} onChange={(e) => update(item.key, 'max_preferred_price', e.target.value)} aria-invalid={!!fieldErrors[`${item.key}.max_preferred_price`]} />
                    </div>
                    <textarea className="wide" aria-label={`Gift ${index + 1} details`} placeholder="Details: size, colour, or anything helpful (optional)" maxLength={1000} rows={2} value={item.description} onChange={(e) => update(item.key, 'description', e.target.value)} />
                    <input className="wide" aria-label={`Gift ${index + 1} Amazon product link`} type="url" placeholder="Specific Amazon.in product link (optional)" maxLength={2048} value={item.product_url} onChange={(e) => update(item.key, 'product_url', e.target.value)} />
                    {item.product_name.trim() && <a className="wish-search-link wide" href={budgetSearchUrl(item.product_name.trim(), searchCap)} target="_blank" rel="noreferrer noopener">Search for this idea under {money(searchCap, currency)} on Amazon.in ↗</a>}
                    {Object.entries(fieldErrors).filter(([key, message]) => key.startsWith(`${item.key}.`) && message).map(([key, message]) => <p key={key} className="field-error wide">{message}</p>)}
                    {estimateOver && <p className="field-hint wide">This estimate is above the {money(budget, currency)} event budget.</p>}
                    <p className="field-hint wide">Amazon catalog details aren’t connected. Search links use a maximum of {money(searchCap, currency)}; Amazon prices and availability may change.</p>
                  </div>
                  <button type="button" className="icon-btn" aria-label={`Remove gift ${index + 1}`} onClick={() => setItems((list) => list.filter((row) => row.key !== item.key))}>×</button>
                </motion.li>
              })}
            </AnimatePresence>
          </ul>
          <ErrorNote error={error} />
          <div className="btn-row">
            <button type="button" className="btn btn-ghost" onClick={() => setItems((list) => [...list, blank()])} disabled={items.length >= 50}>+ Add another idea</button>
            <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? 'Saving…' : flash ? 'Saved ✓' : 'Save wishlist'}</button>
          </div>
          {saved?.discovery?.amazon_search_url && <p className="small muted discovery">Need more ideas? <a href={saved.discovery.amazon_search_url} target="_blank" rel="noreferrer noopener">Browse Amazon.in under {money(saved.discovery.max_price ?? event.budget.amount, currency)} ↗</a></p>}
        </form>
      )}
    </Panel>
  )
}
