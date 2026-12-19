import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { ErrorNote, Panel, Spinner } from '../ui.jsx'

/**
 * Soft preference ("I'd love a gift from") plus the two hard restrictions.
 * A person can't be both a preferred and a forbidden giver: picking one clears
 * the other, so the matcher never receives contradictory input.
 */
function ChipGroup({ legend, hint, people, selected, onToggle, tone }) {
  return (
    <fieldset className="chip-group">
      <legend>{legend}</legend>
      {hint && <p className="field-hint">{hint}</p>}
      <div className="chips">
        {people.map((p) => {
          const on = selected.includes(p.participant_id)
          return (
            <button
              type="button"
              key={p.participant_id}
              className={`chip chip-${tone} ${on ? 'is-on' : ''}`}
              aria-pressed={on}
              onClick={() => onToggle(p.participant_id)}
            >
              {on && <span aria-hidden="true">{tone === 'love' ? '♥ ' : '✕ '}</span>}
              {p.display_name}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

export default function DrawSettings({ event, userId, me, roster }) {
  const [prefs, setPrefs] = useState(null)
  const [noFrom, setNoFrom] = useState(null)
  const [noTo, setNoTo] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [flash, setFlash] = useState(false)
  const open = event.status === 'open'
  const others = roster.filter((p) => p.status === 'active' && p.participant_id !== me.participant_id)
  const activeIds = new Set(others.map((p) => p.participant_id))

  const load = () => {
    if (!open) return
    setLoadError(null)
    Promise.all([api.getPreferences(event.event_id, userId), api.getRestrictions(event.event_id, userId)])
      .then(([p, r]) => {
        setPrefs(p.preferred_giver_ids)
        setNoFrom(r.forbidden_giver_ids)
        setNoTo(r.forbidden_recipient_ids)
        setDirty(false)
      })
      .catch(setLoadError)
  }
  useEffect(load, [event.event_id, userId, open])

  if (!open)
    return (
      <Panel kicker="Private" title="Draw preferences">
        <p className="muted">Locked: names have been drawn. Your preferences were used privately and nobody else can see them.</p>
      </Panel>
    )

  const toggle = (setter, id, clear) => {
    setter((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]))
    clear?.((list) => list.filter((x) => x !== id))
    setDirty(true)
    setError(null)
  }

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      // People who withdrew since loading can no longer be referenced.
      const keep = (l) => l.filter((id) => activeIds.has(id))
      await api.savePreferences(event.event_id, userId, keep(prefs))
      await api.saveRestrictions(event.event_id, userId, keep(noFrom), keep(noTo))
      setPrefs(keep(prefs))
      setNoFrom(keep(noFrom))
      setNoTo(keep(noTo))
      setDirty(false)
      setFlash(true)
      setTimeout(() => setFlash(false), 2200)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const ready = prefs && noFrom && noTo
  const blocked = ready ? new Set([...noTo]).size : 0

  return (
    <Panel kicker="Private: never shown to anyone" title="Shape your draw">
      {loadError && <ErrorNote error={loadError} onRetry={load} />}
      {!ready && !loadError && <Spinner />}
      {ready && others.length === 0 && <p className="muted">Once friends join, you can choose who you’d love to hear from.</p>}
      {ready && others.length > 0 && (
        <div className="stack">
          <ChipGroup
            tone="love"
            legend="I’d love a gift from…"
            hint="A wish, not a guarantee. The draw honours as many of these as it can."
            people={others}
            selected={prefs}
            onToggle={(id) => toggle(setPrefs, id, setNoFrom)}
          />
          <ChipGroup
            tone="no"
            legend="Please don’t draw me a gift from…"
            people={others}
            selected={noFrom}
            onToggle={(id) => toggle(setNoFrom, id, setPrefs)}
          />
          <ChipGroup tone="no" legend="Please don’t make me gift…" people={others} selected={noTo} onToggle={(id) => toggle(setNoTo, id)} />
          {blocked > 0 && blocked >= others.length && (
            <p className="field-error">You’ve ruled out everyone you could gift. The draw will be impossible.</p>
          )}
          <ErrorNote error={error} />
          <div className="btn-row">
            <button className="btn btn-primary" onClick={save} disabled={busy || !dirty}>
              {busy ? 'Saving…' : flash ? 'Saved ✓' : dirty ? 'Save preferences' : 'Saved'}
            </button>
          </div>
        </div>
      )}
    </Panel>
  )
}
