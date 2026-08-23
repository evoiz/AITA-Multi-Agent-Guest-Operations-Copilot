import { useCallback, useState, type FormEvent } from 'react'
import { createProperty, listCompanies, listProperties } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'

export function PropertiesSection() {
  const { m } = useI18n()
  const propertiesFetcher = useCallback(() => listProperties(), [])
  const companiesFetcher = useCallback(() => listCompanies(), [])
  const properties = useAsync(propertiesFetcher)
  const companies = useAsync(companiesFetcher)

  const [companyId, setCompanyId] = useState('')
  const [name, setName] = useState('')
  const [address, setAddress] = useState('')
  const [timezone, setTimezone] = useState('UTC')
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState<unknown>(null)

  const companyOptions = companies.data ?? []
  const selectedCompany = companyId || companyOptions[0]?.id || ''

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedCompany) return
    setBusy(true)
    setFormError(null)
    try {
      await createProperty({
        company_id: selectedCompany,
        name: name.trim(),
        address: address.trim(),
        timezone: timezone.trim() || 'UTC',
      })
      setName('')
      setAddress('')
      properties.reload()
    } catch (e) {
      setFormError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.admin.sectionProperties}</h2>
      <ErrorNote error={properties.error ?? companies.error} />
      {properties.loading && <p className="muted">{m.admin.loading}</p>}
      {properties.data && properties.data.length === 0 && (
        <EmptyState>{m.admin.propertiesEmpty}</EmptyState>
      )}

      {properties.data && properties.data.length > 0 && (
        <div className="table-scroll">
          <table className="table table--cards">
            <thead>
              <tr>
                <th>{m.admin.propertyName}</th>
                <th>{m.admin.propertyAddress}</th>
                <th>{m.admin.propertyTimezone}</th>
                <th>{m.admin.sectionPolicies}</th>
              </tr>
            </thead>
            <tbody>
              {properties.data.map((p) => (
                <tr key={p.id}>
                  <td data-label={m.admin.propertyName}>
                    <bdi>{p.name}</bdi>
                  </td>
                  <td data-label={m.admin.propertyAddress}>
                    {p.address ? <bdi>{p.address}</bdi> : '—'}
                  </td>
                  <td data-label={m.admin.propertyTimezone}>
                    <span className="code">{p.timezone}</span>
                  </td>
                  <td data-label={m.admin.sectionPolicies}>
                    {m.admin.policyCount(p.policy_count)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <form className="inline-form form-grid" onSubmit={submit}>
        <Field label={m.admin.propertyCompany}>
          {(id) => (
            <select
              id={id}
              className="input"
              value={selectedCompany}
              onChange={(e) => setCompanyId(e.target.value)}
            >
              {companyOptions.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={m.admin.propertyName}>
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
        <Field label={m.admin.propertyAddress}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="auto"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.propertyTimezone}>
          {(id) => (
            <input
              id={id}
              className="input code"
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
            />
          )}
        </Field>
        <div className="form-actions">
          <button
            type="submit"
            className="btn btn--primary"
            disabled={busy || !selectedCompany}
          >
            {m.admin.addProperty}
          </button>
        </div>
      </form>
      <ErrorNote error={formError} />
    </section>
  )
}
