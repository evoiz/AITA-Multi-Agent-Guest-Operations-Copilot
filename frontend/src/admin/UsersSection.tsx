import { useCallback, useState, type FormEvent } from 'react'
import {
  createUser,
  listUsers,
  updateUser,
  type UserRole,
} from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n, roleLabel } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'
import { SetPasswordForm } from './SetPasswordForm'

const ROLES: UserRole[] = ['viewer', 'operator', 'admin']

export function UsersSection() {
  const { m } = useI18n()
  const fetcher = useCallback(() => listUsers(), [])
  const users = useAsync(fetcher)

  const [passwordFor, setPasswordFor] = useState<string | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)

  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [role, setRole] = useState<UserRole>('viewer')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const patch = async (
    id: string,
    body: { role?: UserRole; is_active?: boolean },
  ) => {
    setActionError(null)
    try {
      await updateUser(id, body)
      users.reload()
    } catch (e) {
      setActionError(e)
    }
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setActionError(null)
    try {
      await createUser({
        email: email.trim(),
        display_name: displayName.trim(),
        role,
        ...(password ? { password } : {}),
      })
      setEmail('')
      setDisplayName('')
      setPassword('')
      setRole('viewer')
      users.reload()
    } catch (e) {
      setActionError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.admin.sectionUsers}</h2>
      <ErrorNote error={users.error ?? actionError} />
      {users.loading && <p className="muted">{m.admin.loading}</p>}
      {users.data && users.data.length === 0 && (
        <EmptyState>{m.admin.usersEmpty}</EmptyState>
      )}

      {users.data && users.data.length > 0 && (
        <div className="table-scroll">
          <table className="table table--cards">
            <thead>
              <tr>
                <th>{m.admin.userEmail}</th>
                <th>{m.admin.userDisplayName}</th>
                <th>{m.admin.userRole}</th>
                <th>{m.admin.active}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {users.data.map((u) => (
                <tr key={u.id}>
                  <td data-label={m.admin.userEmail}>
                    <span className="code">{u.email}</span>
                  </td>
                  <td data-label={m.admin.userDisplayName}>
                    {u.display_name ? <bdi>{u.display_name}</bdi> : '—'}
                  </td>
                  <td data-label={m.admin.userRole}>
                    <select
                      className="input"
                      style={{ inlineSize: 'auto' }}
                      aria-label={m.admin.userRole}
                      value={u.role}
                      onChange={(e) =>
                        patch(u.id, { role: e.target.value as UserRole })
                      }
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {roleLabel(m, r)}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td data-label={m.admin.active}>
                    <button
                      type="button"
                      className={`btn btn--sm ${u.is_active ? '' : 'btn--ghost'}`}
                      onClick={() => patch(u.id, { is_active: !u.is_active })}
                    >
                      {u.is_active ? m.admin.active : m.admin.inactive}
                    </button>
                  </td>
                  <td className="cell-actions">
                    <div className="stack stack--tight">
                      <span className="muted">
                        {u.has_password ? m.admin.canSignIn : m.admin.noPassword}
                      </span>
                      {passwordFor === u.id ? (
                        <SetPasswordForm
                          userId={u.id}
                          onDone={() => {
                            setPasswordFor(null)
                            users.reload()
                          }}
                          onCancel={() => setPasswordFor(null)}
                        />
                      ) : (
                        <button
                          type="button"
                          className="btn btn--sm"
                          onClick={() => setPasswordFor(u.id)}
                        >
                          {m.admin.setPassword}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <form className="inline-form form-grid" onSubmit={submit}>
        <Field label={m.admin.userEmail}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="ltr"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.userDisplayName}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="auto"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.userRole}>
          {(id) => (
            <select
              id={id}
              className="input"
              value={role}
              onChange={(e) => setRole(e.target.value as UserRole)}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {roleLabel(m, r)}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={m.admin.userPassword} hint={m.admin.userPasswordHint}>
          {(id, describedBy) => (
            <input
              id={id}
              aria-describedby={describedBy}
              className="input"
              type="password"
              autoComplete="new-password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>
        <div className="form-actions">
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {m.admin.addUser}
          </button>
        </div>
      </form>
    </section>
  )
}
