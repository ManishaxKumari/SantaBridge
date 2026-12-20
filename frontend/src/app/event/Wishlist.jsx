import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { api } from '../api.js'
import { ErrorNote, Panel, Spinner, money, relative, when } from '../ui.jsx'

const blank = () => ({ key: crypto.randomUUID(), product_name: '', description: '', estimated_price: '' })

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
    api
      .getWishlist(event.event_id, userId)
      .then((w) => {
        setSaved(w)
        setItems(w.items.map((i) => ({ key: i.item_id, product_name: i.product_name, description: i.description ?? '', estimated_price: String(i.estimated_price) })))
      })
      .catch(setLoadError)
  }
  useEffect(load, [event.event_id, userId])

  const update = (key, field, value) => {
    setItems((list) => list.map((i) => (i.key === key ? { ...i, [field]: value } : i)))
    setFieldErrors((e) => ({ ...e, [`${key}.${field}`]: null }))
  }

  const save = async (e) => {
    e.preventDefault()
    setError(null)
    const errs = {}
    const rows = items.filter((i) => i.product_name.trim() || i.estimated_price.trim() || i.description.trim())
    rows.forEach((i) => {
      if (!i.product_name.trim()) errs[`${i.key}.product_name`] = 'Name the gift.'
      if (!(Number(i.estimated_price) > 0) || !/^\d+(\.\d{1,2})?$/.test(i.estimated_price.trim()))
        errs[`${i.key}.estimated_price`] = 'Enter a price, e.g. 799 or 12.50.'
    })
    setFieldErrors(errs)
    if (Object.keys(errs).length) return
    setBusy(true)
    try {
      const w = await api.saveWishlist(
        event.event_id,
        userId,
        rows.map((i) => ({
          product_name: i.product_name.trim(),
          description: i.description.trim() || null,
          estimated_price: i.estimated_price.trim(),
        })),
      )
      setSaved(w)
      setItems(w.items.map((i) => ({ key: i.item_id, product_name: i.product_name, description: i.description ?? '', estimated_price: String(i.estimated_price) })))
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
          {saved?.items.length ? (
            <ul className="wish-readonly">
              {saved.items.map((i) => (
                <li key={i.item_id}>
                  <span className="grow">
                    <strong>{i.product_name}</strong>
                    {i.description && <span className="muted"> · {i.description}</span>}
                  </span>
                  <span>{money(i.estimated_price, i.currency)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">You didn’t add any wishes. Your Santa will have to improvise.</p>
          )}
          <p className="muted small">
            {event.status !== 'open' ? 'Wishlists lock once names are drawn.' : `Wishlists closed ${when(event.wishlist_deadline)}.`}
          </p>
        </>
      )}
      {items && !closed && (
        <form onSubmit={save} noValidate>
          {items.length === 0 && <p className="muted">Nothing here yet. Add a few ideas to help your Secret Santa choose.</p>}
          <ul className="wish-list">
            <AnimatePresence initial={false}>
              {items.map((i, n) => {
                const over = Number(i.estimated_price) > budget
                return (
                  <motion.li
                    key={i.key}
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: 'auto' }}
                    exit={{ opacity: 0, height: 0 }}
                    className="wish-item"
                  >
                    <span className="wish-n">{String(n + 1).padStart(2, '0')}</span>
                    <div className="wish-fields">
                      <input
                        aria-label={`Gift ${n + 1} name`}
                        placeholder="Gift, e.g. Wool scarf"
                        maxLength={160}
                        value={i.product_name}
                        onChange={(e) => update(i.key, 'product_name', e.target.value)}
                        aria-invalid={!!fieldErrors[`${i.key}.product_name`]}
                      />
                      <div className="input-group">
                        <span className="input-affix">{currency}</span>
                        <input
                          aria-label={`Gift ${n + 1} price`}
                          inputMode="decimal"
                          placeholder="Price"
                          value={i.estimated_price}
                          onChange={(e) => update(i.key, 'estimated_price', e.target.value)}
                          aria-invalid={!!fieldErrors[`${i.key}.estimated_price`]}
                        />
                      </div>
                      <input
                        className="wide"
                        aria-label={`Gift ${n + 1} details`}
                        placeholder="Details: size, colour, link… (optional)"
                        maxLength={1000}
                        value={i.description}
                        onChange={(e) => update(i.key, 'description', e.target.value)}
                      />
                      {(fieldErrors[`${i.key}.product_name`] || fieldErrors[`${i.key}.estimated_price`]) && (
                        <p className="field-error wide">{fieldErrors[`${i.key}.product_name`] || fieldErrors[`${i.key}.estimated_price`]}</p>
                      )}
                      {over && !fieldErrors[`${i.key}.estimated_price`] && (
                        <p className="field-hint wide">Above the {money(budget, currency)} budget. Fine as a stretch idea.</p>
                      )}
                    </div>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Remove gift ${n + 1}`}
                      onClick={() => setItems((list) => list.filter((x) => x.key !== i.key))}
                    >
                      ×
                    </button>
                  </motion.li>
                )
              })}
            </AnimatePresence>
          </ul>
          <ErrorNote error={error} />
          <div className="btn-row">
            <button type="button" className="btn btn-ghost" onClick={() => setItems((l) => [...l, blank()])} disabled={items.length >= 50}>
              + Add another idea
            </button>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? 'Saving…' : flash ? 'Saved ✓' : 'Save wishlist'}
            </button>
          </div>
          {saved?.discovery?.amazon_search_url && (
            <p className="small muted discovery">
              Stuck for ideas?{' '}
              <a href={saved.discovery.amazon_search_url} target="_blank" rel="noreferrer noopener">
                Browse gifts around {money(budget, currency)} on Amazon ↗
              </a>
            </p>
          )}
        </form>
      )}
    </Panel>
  )
}
