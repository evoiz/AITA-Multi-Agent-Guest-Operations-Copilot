import { useCallback, useEffect, useState } from 'react'
import {
  ApiError,
  cancelReservation,
  createCompany,
  createPolicy,
  createProperty,
  createReservation,
  createUser,
  deletePolicy,
  listCompanies,
  listAdminReservations,
  listPolicies,
  listProperties,
  listUsers,
  updatePolicy,
  setUserPassword,
  updateUser,
  type Company,
  type Operator,
  type PolicyRecord,
  type PropertyRecord,
  type ReservationRecord,
  type UserRole,
} from '../api/client'

/**
 * Onboarding: the reference data the agents treat as ground truth.
 *
 * Everything here needs the admin role. The tab is hidden for anyone else, so
 * reaching this panel without rights means a role changed mid-session — which
 * is why it renders one explanation rather than a screenful of failures.
 */

const date = (value: string | null) => (value ? new Date(value).toLocaleDateString() : '—')

function useAdminError() {
  const [error, setError] = useState<ApiError | string | null>(null)
  const show = (e: unknown) =>
    setError(e instanceof ApiError ? e : 'Something went wrong')
  const text =
    error instanceof ApiError ? `${error.signal}: ${error.message}` : error
  return { error, text, show, clear: () => setError(null) }
}


export function AdminPanel({ onDataChanged }: { onDataChanged: () => void }) {
  const [denied, setDenied] = useState<string | null>(null)

  useEffect(() => {
    listCompanies()
      .then(() => setDenied(null))
      .catch((e) =>
        setDenied(
          e instanceof ApiError
            ? e.status === 401
              ? 'Your session ended. Sign in again to continue.'
              : e.status === 403
                ? 'Your role no longer allows this. Only an administrator can manage properties, policies, reservations and operators.'
                : e.message
            : 'The API is not answering.',
        ),
      )
  }, [])

  if (denied) {
    return (
      <section className="panel">
        <header className="panel-head">
          <h2>Onboarding</h2>
        </header>
        <p className="state state-error">{denied}</p>
      </section>
    )
  }

  return (
    <div className="detail">
      <PropertyAdmin onDataChanged={onDataChanged} />
      <ReservationAdmin onDataChanged={onDataChanged} />
      <UserAdmin />
    </div>
  )
}


// ------------------------------------------------ properties and their policies

function PropertyAdmin({ onDataChanged }: { onDataChanged: () => void }) {
  const [companies, setCompanies] = useState<Company[]>([])
  const [properties, setProperties] = useState<PropertyRecord[] | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [form, setForm] = useState({ company_id: '', name: '', address: '', timezone: 'UTC' })
  const [newCompany, setNewCompany] = useState('')
  const [busy, setBusy] = useState(false)
  const err = useAdminError()

  const load = useCallback(async () => {
    const [c, p] = await Promise.all([listCompanies(), listProperties()])
    setCompanies(c)
    setProperties(p)
    setForm((f) => ({ ...f, company_id: f.company_id || c[0]?.id || '' }))
  }, [])

  useEffect(() => {
    load().catch(err.show)
  }, [load])

  const addCompany = async () => {
    setBusy(true)
    err.clear()
    try {
      const created = await createCompany({ name: newCompany.trim() })
      setNewCompany('')
      await load()
      setForm((f) => ({ ...f, company_id: created.id }))
    } catch (e) {
      err.show(e)
    } finally {
      setBusy(false)
    }
  }

  const addProperty = async () => {
    setBusy(true)
    err.clear()
    try {
      await createProperty({
        company_id: form.company_id,
        name: form.name.trim(),
        address: form.address.trim(),
        timezone: form.timezone.trim() || 'UTC',
      })
      setForm({ ...form, name: '', address: '' })
      await load()
      onDataChanged()
    } catch (e) {
      err.show(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Properties</h2>
        <span className="muted">{properties?.length ?? 0} on file</span>
      </header>

      {!properties && <p className="state">Loading…</p>}
      {properties?.length === 0 && (
        <p className="state">No properties yet. Add the first one below.</p>
      )}

      <ul className="admin-list">
        {properties?.map((p) => (
          <li key={p.id}>
            <button
              className={`case-row ${p.id === selected ? 'is-selected' : ''}`}
              onClick={() => setSelected(p.id === selected ? null : p.id)}
            >
              <div className="case-row-top">
                <strong>{p.name}</strong>
                <span className="chip tone-muted">{p.policy_count} policies</span>
              </div>
              <div className="case-row-meta">
                <span className="muted">{p.address || 'no address'}</span>
                <span className="chip tone-muted">{p.timezone}</span>
              </div>
            </button>
            {p.id === selected && <PolicyAdmin propertyId={p.id} onChanged={load} />}
          </li>
        ))}
      </ul>

      <h4>Add a property</h4>
      <div className="new-case">
        <select
          value={form.company_id}
          onChange={(e) => setForm({ ...form, company_id: e.target.value })}
        >
          {companies.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <input
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          placeholder="Property name"
        />
        <button
          className="btn btn-primary"
          disabled={busy || !form.company_id || form.name.trim().length < 2}
          onClick={addProperty}
        >
          Add
        </button>
      </div>
      <div className="new-case">
        <input
          value={form.address}
          onChange={(e) => setForm({ ...form, address: e.target.value })}
          placeholder="Address (optional)"
        />
        <input
          value={form.timezone}
          onChange={(e) => setForm({ ...form, timezone: e.target.value })}
          placeholder="Timezone, e.g. Europe/Malta"
        />
        <span className="muted">check-in times are local</span>
      </div>

      <h4>Add a company</h4>
      <div className="new-case">
        <input
          value={newCompany}
          onChange={(e) => setNewCompany(e.target.value)}
          placeholder="Company name"
        />
        <span className="muted">a company owns properties</span>
        <button className="btn" disabled={busy || newCompany.trim().length < 2} onClick={addCompany}>
          Add
        </button>
      </div>

      {err.error && <p className="state state-error">{err.text}</p>}
    </section>
  )
}


function PolicyAdmin({ propertyId, onChanged }: { propertyId: string; onChanged: () => void }) {
  const [policies, setPolicies] = useState<PolicyRecord[] | null>(null)
  const [form, setForm] = useState({ topic: '', title: '', content: '', approval: false })
  const [busy, setBusy] = useState(false)
  const err = useAdminError()

  const load = useCallback(() => {
    listPolicies(propertyId).then(setPolicies).catch(err.show)
  }, [propertyId])

  useEffect(load, [load])

  const add = async () => {
    setBusy(true)
    err.clear()
    try {
      await createPolicy({
        property_id: propertyId,
        topic: form.topic.trim(),
        title: form.title.trim(),
        content: form.content.trim(),
        requires_manager_approval: form.approval,
      })
      setForm({ topic: '', title: '', content: '', approval: false })
      load()
      onChanged()
    } catch (e) {
      err.show(e)
    } finally {
      setBusy(false)
    }
  }

  const toggleApproval = async (policy: PolicyRecord) => {
    err.clear()
    try {
      await updatePolicy(policy.id, {
        requires_manager_approval: !policy.requires_manager_approval,
      })
      load()
    } catch (e) {
      err.show(e)
    }
  }

  const remove = async (id: string) => {
    err.clear()
    try {
      await deletePolicy(id)
      load()
      onChanged()
    } catch (e) {
      err.show(e)
    }
  }

  return (
    <div className="policy-editor">
      <h4>Policies</h4>
      {!policies && <p className="state">Loading…</p>}
      {policies?.length === 0 && (
        <p className="state">
          No policies. Until one exists the agents have nothing to ground an answer in
          and will say the information is missing.
        </p>
      )}
      <ul className="policy-list">
        {policies?.map((p) => (
          <li key={p.id}>
            <code>{p.topic}</code>
            <span>{p.title}</span>
            <button
              className={`chip ${p.requires_manager_approval ? 'tone-warn' : 'tone-muted'}`}
              onClick={() => toggleApproval(p)}
              title="When on, every case touching this topic is escalated for a human decision"
            >
              {p.requires_manager_approval ? 'needs manager' : 'auto-answerable'}
            </button>
            <button className="btn btn-small btn-danger" onClick={() => remove(p.id)}>
              Delete
            </button>
          </li>
        ))}
      </ul>

      <div className="new-case">
        <input
          value={form.topic}
          onChange={(e) => setForm({ ...form, topic: e.target.value })}
          placeholder="topic, e.g. luggage_storage"
        />
        <input
          value={form.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
          placeholder="Title"
        />
        <button
          className="btn btn-primary"
          disabled={busy || form.topic.trim().length < 2 || form.title.trim().length < 2}
          onClick={add}
        >
          Add policy
        </button>
      </div>
      <textarea
        value={form.content}
        onChange={(e) => setForm({ ...form, content: e.target.value })}
        placeholder="What the rule actually says — the agents may only state what is written here."
        rows={2}
      />
      <label className="inline">
        <input
          type="checkbox"
          checked={form.approval}
          onChange={(e) => setForm({ ...form, approval: e.target.checked })}
        />
        <span className="muted">requires manager approval (always escalate this topic)</span>
      </label>
      <p className="muted">
        A brand-new topic works immediately — the agents read their vocabulary from
        the policies on file, so no deploy is needed.
      </p>
      {err.error && <p className="state state-error">{err.text}</p>}
    </div>
  )
}


// -------------------------------------------------------------- reservations

function ReservationAdmin({ onDataChanged }: { onDataChanged: () => void }) {
  const [properties, setProperties] = useState<PropertyRecord[]>([])
  const [reservations, setReservations] = useState<ReservationRecord[] | null>(null)
  const [form, setForm] = useState({
    property_id: '',
    guest_name: '',
    guest_email: '',
    check_in: '',
    check_out: '',
  })
  const [busy, setBusy] = useState(false)
  const err = useAdminError()

  const load = useCallback(async () => {
    const [p, r] = await Promise.all([listProperties(), listAdminReservations()])
    setProperties(p)
    setReservations(r)
    setForm((f) => ({ ...f, property_id: f.property_id || p[0]?.id || '' }))
  }, [])

  useEffect(() => {
    load().catch(err.show)
  }, [load])

  const add = async () => {
    setBusy(true)
    err.clear()
    try {
      await createReservation({
        property_id: form.property_id,
        guest_name: form.guest_name.trim(),
        guest_email: form.guest_email.trim(),
        check_in: new Date(form.check_in).toISOString(),
        check_out: new Date(form.check_out).toISOString(),
      })
      setForm({ ...form, guest_name: '', guest_email: '', check_in: '', check_out: '' })
      await load()
      // The new-case form picks from this list, so it must refresh too.
      onDataChanged()
    } catch (e) {
      err.show(e)
    } finally {
      setBusy(false)
    }
  }

  const cancel = async (id: string) => {
    err.clear()
    try {
      await cancelReservation(id)
      await load()
      onDataChanged()
    } catch (e) {
      err.show(e)
    }
  }

  const complete = form.property_id && form.guest_name.trim() && form.check_in && form.check_out

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Reservations</h2>
        <span className="muted">{reservations?.length ?? 0} on file</span>
      </header>

      {!reservations && <p className="state">Loading…</p>}
      {reservations?.length === 0 && (
        <p className="state">No reservations. A guest message must belong to one.</p>
      )}

      <ul className="admin-list">
        {reservations?.map((r) => (
          <li key={r.id} className="admin-row">
            <div>
              <strong>{r.guest_name}</strong>
              <span className="muted"> · {r.property_name}</span>
              <br />
              <span className="muted">
                {date(r.check_in)} → {date(r.check_out)}
              </span>
            </div>
            <span className={`chip ${r.status === 'cancelled' ? 'tone-muted' : 'tone-ok'}`}>
              {r.status}
            </span>
            {r.status !== 'cancelled' && (
              <button className="btn btn-small" onClick={() => cancel(r.id)}>
                Cancel
              </button>
            )}
          </li>
        ))}
      </ul>

      <h4>Add a reservation</h4>
      <div className="new-case">
        <select
          value={form.property_id}
          onChange={(e) => setForm({ ...form, property_id: e.target.value })}
        >
          {properties.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <input
          value={form.guest_name}
          onChange={(e) => setForm({ ...form, guest_name: e.target.value })}
          placeholder="Guest name"
        />
        <button className="btn btn-primary" disabled={busy || !complete} onClick={add}>
          Add
        </button>
      </div>
      <div className="new-case">
        <input
          value={form.guest_email}
          onChange={(e) => setForm({ ...form, guest_email: e.target.value })}
          placeholder="Guest email (optional)"
        />
        <input
          type="date"
          value={form.check_in}
          onChange={(e) => setForm({ ...form, check_in: e.target.value })}
        />
        <input
          type="date"
          value={form.check_out}
          onChange={(e) => setForm({ ...form, check_out: e.target.value })}
        />
      </div>
      <p className="muted">
        There is no delete: a reservation carries its cases and their agent traces, so
        it is cancelled instead.
      </p>

      {err.error && <p className="state state-error">{err.text}</p>}
    </section>
  )
}


// --------------------------------------------------------------------- users

const ROLES: UserRole[] = ['viewer', 'operator', 'admin']

function UserAdmin() {
  const [users, setUsers] = useState<Operator[] | null>(null)
  const [form, setForm] = useState<{
    email: string
    display_name: string
    role: UserRole
    password: string
  }>({ email: '', display_name: '', role: 'operator', password: '' })
  const [busy, setBusy] = useState(false)
  const err = useAdminError()

  const load = useCallback(() => {
    listUsers().then(setUsers).catch(err.show)
  }, [])

  useEffect(load, [load])

  const add = async () => {
    setBusy(true)
    err.clear()
    try {
      await createUser({
        email: form.email.trim(),
        display_name: form.display_name.trim(),
        role: form.role,
        password: form.password || undefined,
      })
      setForm({ email: '', display_name: '', role: 'operator', password: '' })
      load()
    } catch (e) {
      err.show(e)
    } finally {
      setBusy(false)
    }
  }

  const change = async (id: string, body: { role?: UserRole; is_active?: boolean }) => {
    err.clear()
    try {
      await updateUser(id, body)
      load()
    } catch (e) {
      err.show(e)
    }
  }

  const resetPassword = async (u: Operator) => {
    const next = window.prompt(`New password for ${u.email} (at least 8 characters)`)
    if (!next) return
    err.clear()
    try {
      await setUserPassword(u.id, next)
      load()
    } catch (e) {
      err.show(e)
    }
  }

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Operators</h2>
        <span className="muted">{users?.length ?? 0} accounts</span>
      </header>

      {!users && <p className="state">Loading…</p>}

      <ul className="admin-list">
        {users?.map((u) => (
          <li key={u.id} className="admin-row">
            <div>
              <strong>{u.display_name || u.email}</strong>
              <br />
              <span className="muted">{u.email}</span>
            </div>
            <select value={u.role} onChange={(e) => change(u.id, { role: e.target.value as UserRole })}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <span
              className={`chip ${u.has_password ? 'tone-muted' : 'tone-warn'}`}
              title={
                u.has_password
                  ? 'This account can sign in'
                  : 'No password set, so this account cannot sign in yet'
              }
            >
              {u.has_password ? 'can sign in' : 'no password'}
            </span>
            <button className="btn btn-small" onClick={() => resetPassword(u)}>
              Set password
            </button>
            <button
              className={`chip ${u.is_active ? 'tone-ok' : 'tone-muted'}`}
              onClick={() => change(u.id, { is_active: !u.is_active })}
              title="Deactivated operators keep their decisions in the audit trail"
            >
              {u.is_active ? 'active' : 'inactive'}
            </button>
          </li>
        ))}
      </ul>

      <h4>Add an operator</h4>
      <div className="new-case">
        <input
          value={form.email}
          onChange={(e) => setForm({ ...form, email: e.target.value })}
          placeholder="email@company.example"
        />
        <input
          value={form.display_name}
          onChange={(e) => setForm({ ...form, display_name: e.target.value })}
          placeholder="Display name"
        />
        <button
          className="btn btn-primary"
          disabled={busy || !form.email.includes('@')}
          onClick={add}
        >
          Add
        </button>
      </div>
      <div className="new-case">
        <input
          type="password"
          value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
          placeholder="Password (optional, min 8)"
          autoComplete="new-password"
        />
        <span className="muted">
          leave empty to provision the account now and set a password later
        </span>
      </div>
      <div className="new-case">
        <select
          value={form.role}
          onChange={(e) => setForm({ ...form, role: e.target.value as UserRole })}
        >
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
        <span className="muted">
          viewer reads · operator decides on cases · admin also changes this data
        </span>
      </div>
      <p className="muted">
        Accounts are deactivated, never deleted — their approvals are audit records.
      </p>

      {err.error && <p className="state state-error">{err.text}</p>}
    </section>
  )
}
