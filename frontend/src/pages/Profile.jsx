import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { activeProfile, createProfile, removeProfile, switchProfile, useIdentity } from '../app/identity.js'
import { Field, Notice, PageHead, Panel } from '../app/ui.jsx'

export default function Profile() {
  const s = useIdentity()
  const me = activeProfile(s)
  const [params] = useSearchParams()
  const next = params.get('next')
  const safeNext = next && next.startsWith('/') && !next.startsWith('//') ? next : '/events'
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [error, setError] = useState(null)

  const submit = (e) => {
    e.preventDefault()
    if (!name.trim()) return setError('Tell us what your friends call you.')
    if (s.profiles.some((p) => p.name.toLowerCase() === name.trim().toLowerCase()))
      return setError('There’s already someone with that name in this browser. Pick them below instead.')
    createProfile(name)
    navigate(safeNext)
  }

  return (
    <div className="narrow">
      <PageHead eyebrow="Who’s giving?" title="Sign in">
        <p>
          Enter your name to start. You can add several people here, which is handy when you want to try a whole
          exchange from one laptop.
        </p>
      </PageHead>

      <Panel>
        <form onSubmit={submit} className="stack" noValidate>
          <Field label="Your name" id="name" error={error}>
            <input
              id="name"
              autoFocus
              autoComplete="given-name"
              maxLength={120}
              value={name}
              onChange={(e) => (setName(e.target.value), setError(null))}
              placeholder="e.g. Priya"
            />
          </Field>
          <button className="btn btn-primary" type="submit">
            Continue
          </button>
        </form>
      </Panel>

      {s.profiles.length > 0 && (
        <Panel title="People in this browser" kicker="Switch">
          <ul className="people-list">
            {s.profiles.map((p) => (
              <li key={p.userId} className={p.userId === me?.userId ? 'is-current' : ''}>
                <span className="avatar" aria-hidden="true">
                  {p.name.slice(0, 1).toUpperCase()}
                </span>
                <span className="grow">
                  {p.name}
                  {p.userId === me?.userId && <span className="tag">current</span>}
                </span>
                <button
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    switchProfile(p.userId)
                    navigate(safeNext)
                  }}
                >
                  Continue as {p.name}
                </button>
                <button
                  className="icon-btn"
                  aria-label={`Remove ${p.name} from this browser`}
                  onClick={() => {
                    if (window.confirm(`Remove ${p.name} from this browser? Their events stay on the server.`)) removeProfile(p.userId)
                  }}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <Notice title="About this sign-in">
        This is a development stand-in. Profiles live only in this browser and the server takes them on trust. Amazon
        Cognito replaces this before launch.
      </Notice>
    </div>
  )
}
