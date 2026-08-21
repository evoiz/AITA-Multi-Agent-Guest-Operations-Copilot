import { useEffect, useState } from 'react'
import {
  ApiError,
  getOperatorEmail,
  listUsers,
  setOperatorEmail,
  type Operator,
} from '../api/client'

/**
 * Who am I acting as.
 *
 * This is a role switcher for a demo, not a login: the selection is sent as
 * an identity header and the server trusts it. It exists so an approval is
 * attributable to a real operator row, and so role enforcement is visible —
 * pick the viewer and the decision buttons stop working.
 */
export function UserSwitcher({ onChange }: { onChange: () => void }) {
  const [users, setUsers] = useState<Operator[] | null>(null)
  const [current, setCurrent] = useState<string | null>(getOperatorEmail())
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // Reading the roster needs admin rights, so an operator or viewer sees
    // just their own identity. Failing quietly is right here: the switcher is
    // a convenience, not the app.
    listUsers(true)
      .then(setUsers)
      .catch((e) => setError(e instanceof ApiError ? e.signal : 'unavailable'))
  }, [current])

  const pick = (email: string) => {
    const next = email || null
    setOperatorEmail(next)
    setCurrent(next)
    onChange()
  }

  const me = users?.find((u) => u.email === current)

  return (
    <label className="switcher" title="Sent as X-User-Email. Identification, not authentication.">
      <span className="muted">acting as</span>
      <select value={current ?? ''} onChange={(e) => pick(e.target.value)}>
        <option value="">unattributed (no identity)</option>
        {users?.map((u) => (
          <option key={u.id} value={u.email}>
            {u.display_name || u.email} · {u.role}
          </option>
        ))}
        {/* Keep the current selection visible even when the roster cannot be
            read with this identity's rights. */}
        {!users && current && <option value={current}>{current}</option>}
      </select>
      {me && <span className={`chip ${me.role === 'admin' ? 'tone-ok' : 'tone-muted'}`}>{me.role}</span>}
      {error && !users && <span className="chip tone-muted">roster: {error}</span>}
    </label>
  )
}
