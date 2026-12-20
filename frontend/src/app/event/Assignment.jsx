import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { api } from '../api.js'
import { rememberSeen, seenFor, useIdentity } from '../identity.js'
import { ErrorNote, Notice, Panel, money } from '../ui.jsx'

function TheirWishlist({ wishlist, event }) {
  if (!wishlist) return null
  const name = wishlist.recipient_display_name
  return (
    <div className="their-wishes">
      <p className="kicker kicker-sm">{name}’s wishlist</p>
      {wishlist.items.length === 0 ? (
        <p className="muted small">{name} hasn’t added gift ideas. Choose something thoughtful and make it a surprise.</p>
      ) : (
        <ul>
          {wishlist.items.map((item) => (
            <li key={item.item_id}>
              {item.image_url && <img className="wish-product-image" src={item.image_url} alt="" loading="lazy" />}
              <div>
                <strong>{item.product_name}</strong>
                {item.description && <span className="muted small">{item.description}</span>}
                {item.max_preferred_price != null && <span className="muted small">Preferred maximum: {money(item.max_preferred_price, item.currency)}</span>}
              </div>
              {item.estimated_price != null && <span className="their-price">{money(item.estimated_price, item.currency)}</span>}
              <a className="their-link" href={item.product_url || item.amazon_search_url} target="_blank" rel="noreferrer noopener">
                Find it ↗
              </a>
            </li>
          ))}
        </ul>
      )}
      <a className="link small" href={wishlist.discovery.amazon_search_url} target="_blank" rel="noreferrer noopener">
        Browse other gift ideas around {money(event.budget.amount, event.budget.currency)} ↗
      </a>
    </div>
  )
}

function GiftBox({ open, onOpen, busy }) {
  return (
    <button className={`giftbox ${open ? 'is-open' : ''}`} onClick={onOpen} disabled={open || busy} aria-label="Unwrap your assignment">
      <motion.span
        className="giftbox-lid"
        animate={open ? { y: -140, rotate: -24, opacity: 0 } : { y: [0, -6, 0] }}
        transition={open ? { duration: 0.9, ease: [0.19, 1, 0.22, 1] } : { duration: 1.8, repeat: Infinity, ease: 'easeInOut' }}
      >
        <span className="giftbox-bow" />
      </motion.span>
      <motion.span className="giftbox-body" animate={open ? { y: 30, opacity: 0, scale: 0.9 } : {}} transition={{ duration: 0.8, delay: 0.15 }} />
      <span className="giftbox-glow" />
    </button>
  )
}

export default function Assignment({ event, userId }) {
  const s = useIdentity()
  const seen = seenFor(s, event.event_id, userId)
  const [assignment, setAssignment] = useState(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [change, setChange] = useState(null)
  const [wishlist, setWishlist] = useState(null)
  const [deliveryAddress, setDeliveryAddress] = useState(null)

  const fetchIt = async () => {
    setBusy(true)
    setError(null)
    try {
      const a = await api.myAssignment(event.event_id, userId)
      // Their wishlist is a bonus: if it fails, still show who they drew.
      api.recipientWishlist(event.event_id).then(setWishlist, () => setWishlist(null))
      // Address is independently consented and is returned only to this current
      // giver after reveal. A denied response simply means no address was shared.
      api.getRecipientDeliveryAddress(event.event_id).then(setDeliveryAddress, () => setDeliveryAddress(null))
      const prev = seenFor(null, event.event_id, userId) // latest, not render-time
      if (prev?.recipientId && prev.recipientId !== a.recipient.participant_id) setChange('changed')
      else if (prev?.drawVersion && prev.drawVersion < a.draw_version) setChange('kept')
      rememberSeen(event.event_id, userId, { recipientId: a.recipient.participant_id, drawVersion: a.draw_version, opened: true })
      setAssignment(a)
      setOpen(true)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  // Already unwrapped before: show it straight away (and pick up any change).
  useEffect(() => {
    if (event.status === 'revealed' && seen?.opened && !assignment && !busy) fetchIt()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [event.status, event.draw_version])

  // A recovery bumps the draw version; refetch so changes surface.
  useEffect(() => {
    if (assignment && event.draw_version !== assignment.draw_version) fetchIt()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [event.draw_version])

  if (event.status === 'open')
    return (
      <Panel kicker="Your secret" title="Who you’re gifting" className="panel-assignment">
        <div className="assignment-wait">
          <span className="wait-orb" aria-hidden="true" />
          <p>Your match will be waiting here after the exchange is revealed.</p>
        </div>
      </Panel>
    )

  if (event.status === 'drawn')
    return (
      <Panel kicker="Your secret" title="Who you’re gifting" className="panel-assignment">
        <div className="assignment-wait">
          <span className="wait-orb is-sealed" aria-hidden="true" />
          <p>Your match is ready. It will appear here when the organizer reveals the exchange.</p>
        </div>
      </Panel>
    )

  return (
    <Panel kicker="For your eyes only" title={open ? 'You’re gifting' : 'Your assignment is ready'} className="panel-assignment">
      {change === 'changed' && (
        <Notice tone="gold" title="Plans changed">
          Someone dropped out, so your assignment was updated. Everything below is current.
        </Notice>
      )}
      {change === 'kept' && (
        <Notice title="The exchange has been updated">Your match stayed the same.</Notice>
      )}
      <div className="assignment-stage">
        <AnimatePresence mode="wait">
          {!open ? (
            <motion.div key="box" className="assignment-box" exit={{ opacity: 0 }} transition={{ duration: 0.4, delay: 0.6 }}>
              <GiftBox open={busy} busy={busy} onOpen={fetchIt} />
              <p className="muted small">{busy ? 'Opening your match…' : 'Open your gift when you’re ready. Your match is private.'}</p>
            </motion.div>
          ) : (
            <motion.div
              key="name"
              className="assignment-reveal"
              initial={{ opacity: 0, scale: 0.85, filter: 'blur(12px)' }}
              animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
              transition={{ duration: 1.1, ease: [0.19, 1, 0.22, 1] }}
            >
              <p className="recipient-name">{assignment.recipient.display_name}</p>
              <p className="muted">
                Gift budget: <strong>{money(event.budget.amount, event.budget.currency)}</strong>.
              </p>
              {wishlist?.recipient_participant_id === assignment.recipient.participant_id && (
                <TheirWishlist wishlist={wishlist} event={event} />
              )}
              {deliveryAddress?.recipient?.participant_id === assignment.recipient.participant_id && <div className="delivery-address-card"><p className="kicker kicker-sm">A place to send a little joy</p><strong>{deliveryAddress.delivery_address.label}</strong><address>{deliveryAddress.delivery_address.recipient_name}<br />{deliveryAddress.delivery_address.address_lines.join(', ')}<br />{deliveryAddress.delivery_address.city}, {deliveryAddress.delivery_address.state} {deliveryAddress.delivery_address.postal_code}<br />{deliveryAddress.delivery_address.country_code}</address></div>}
              <button className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>
                Hide
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <ErrorNote error={error} onRetry={fetchIt} />
    </Panel>
  )
}
