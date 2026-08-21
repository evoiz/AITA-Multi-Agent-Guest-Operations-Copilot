import { useCallback, useState, type FormEvent } from 'react'
import { createCompany, listCompanies } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'

export function CompaniesSection() {
  const { m } = useI18n()
  const fetcher = useCallback(() => listCompanies(), [])
  const { data, error, loading, reload } = useAsync(fetcher)

  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState<unknown>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setFormError(null)
    try {
      await createCompany({ name: name.trim() })
      setName('')
      reload()
    } catch (e) {
      setFormError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.admin.sectionCompanies}</h2>
      <ErrorNote error={error} />
      {loading && <p className="muted">{m.admin.loading}</p>}
      {data && data.length === 0 && <EmptyState>{m.admin.companiesEmpty}</EmptyState>}
      {data && data.length > 0 && (
        <ul className="stack--tight" style={{ paddingInlineStart: 'var(--space-4)' }}>
          {data.map((c) => (
            <li key={c.id} dir="auto">
              {c.name}
            </li>
          ))}
        </ul>
      )}

      <form className="inline-form form-grid" onSubmit={submit}>
        <Field label={m.admin.companyName}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="auto"
              required
              minLength={2}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <div className="form-actions">
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {m.admin.addCompany}
          </button>
        </div>
      </form>
      <ErrorNote error={formError} />
    </section>
  )
}
