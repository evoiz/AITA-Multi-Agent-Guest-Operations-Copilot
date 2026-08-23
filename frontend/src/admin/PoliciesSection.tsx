import { useCallback, useState, type FormEvent } from 'react'
import {
  createPolicy,
  deletePolicy,
  listPolicies,
  listProperties,
  updatePolicy,
} from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'

export function PoliciesSection() {
  const { m } = useI18n()
  const propertiesFetcher = useCallback(() => listProperties(), [])
  const properties = useAsync(propertiesFetcher)

  const [propertyId, setPropertyId] = useState('')
  const selected = propertyId || properties.data?.[0]?.id || ''

  const policiesFetcher = useCallback(
    () => (selected ? listPolicies(selected) : Promise.resolve([])),
    [selected],
  )
  const policies = useAsync(policiesFetcher)

  const [topic, setTopic] = useState('')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [needsManager, setNeedsManager] = useState(false)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<unknown>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!selected) return
    setBusy(true)
    setActionError(null)
    try {
      await createPolicy({
        property_id: selected,
        topic: topic.trim(),
        title: title.trim(),
        content: content.trim(),
        requires_manager_approval: needsManager,
      })
      setTopic('')
      setTitle('')
      setContent('')
      setNeedsManager(false)
      policies.reload()
    } catch (e) {
      setActionError(e)
    } finally {
      setBusy(false)
    }
  }

  const toggleManager = async (id: string, value: boolean) => {
    setActionError(null)
    try {
      await updatePolicy(id, { requires_manager_approval: value })
      policies.reload()
    } catch (e) {
      setActionError(e)
    }
  }

  const remove = async (id: string) => {
    setActionError(null)
    try {
      await deletePolicy(id)
      policies.reload()
    } catch (e) {
      setActionError(e)
    }
  }

  return (
    <section className="card stack stack--tight">
      <div className="spread">
        <h2 className="card-title">{m.admin.sectionPolicies}</h2>
        <select
          className="input"
          style={{ inlineSize: 'auto' }}
          aria-label={m.admin.policyProperty}
          value={selected}
          onChange={(e) => setPropertyId(e.target.value)}
        >
          {(properties.data ?? []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>

      <ErrorNote error={properties.error ?? policies.error ?? actionError} />
      {policies.loading && <p className="muted">{m.admin.loading}</p>}
      {policies.data && policies.data.length === 0 && (
        <EmptyState>{m.admin.policiesEmpty}</EmptyState>
      )}

      {policies.data && policies.data.length > 0 && (
        <div className="table-scroll">
          <table className="table table--cards">
            <thead>
              <tr>
                <th>{m.admin.policyTopic}</th>
                <th>{m.admin.policyTitle}</th>
                <th>{m.admin.policyContent}</th>
                <th>{m.admin.policyNeedsManager}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {policies.data.map((p) => (
                <tr key={p.id}>
                  <td data-label={m.admin.policyTopic}>
                    <span className="code">{p.topic}</span>
                  </td>
                  <td data-label={m.admin.policyTitle}>
                    <bdi>{p.title}</bdi>
                  </td>
                  <td data-label={m.admin.policyContent}>
                    {p.content ? <bdi>{p.content}</bdi> : '—'}
                  </td>
                  <td data-label={m.admin.policyNeedsManager}>
                    <button
                      type="button"
                      className={`btn btn--sm ${p.requires_manager_approval ? '' : 'btn--ghost'}`}
                      title={m.admin.policyNeedsManagerHint}
                      onClick={() =>
                        toggleManager(p.id, !p.requires_manager_approval)
                      }
                    >
                      {p.requires_manager_approval
                        ? m.admin.policyManager
                        : m.admin.policyAuto}
                    </button>
                  </td>
                  <td className="cell-actions">
                    <button
                      type="button"
                      className="btn btn--sm btn--danger"
                      onClick={() => remove(p.id)}
                    >
                      {m.admin.deletePolicy}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <form className="inline-form stack stack--tight" onSubmit={submit}>
        <div className="form-grid">
          <Field label={m.admin.policyTopic} hint={m.admin.policyTopicHint}>
            {(id, describedBy) => (
              <input
                id={id}
                aria-describedby={describedBy}
                className="input code"
                required
                pattern="[a-z][a-z0-9_]{1,63}"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
              />
            )}
          </Field>
          <Field label={m.admin.policyTitle}>
            {(id) => (
              <input
                id={id}
                className="input"
                dir="auto"
                required
                minLength={2}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            )}
          </Field>
        </div>
        <Field label={m.admin.policyContent}>
          {(id) => (
            <textarea
              id={id}
              className="input"
              dir="auto"
              value={content}
              onChange={(e) => setContent(e.target.value)}
            />
          )}
        </Field>
        <label className="cluster" style={{ cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={needsManager}
            onChange={(e) => setNeedsManager(e.target.checked)}
          />
          <span>{m.admin.policyNeedsManager}</span>
          <span className="muted">{m.admin.policyNeedsManagerHint}</span>
        </label>
        <div className="form-actions">
          <button
            type="submit"
            className="btn btn--primary"
            disabled={busy || !selected}
          >
            {m.admin.addPolicy}
          </button>
        </div>
      </form>
    </section>
  )
}
