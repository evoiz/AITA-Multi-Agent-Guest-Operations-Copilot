import { useCallback, useState, type FormEvent } from 'react'
import {
  cancelReservation,
  createReservation,
  listAdminReservations,
  listProperties,
} from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n, reservationStatusLabel } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'

export function ReservationsSection() {
  const { m, formatDate } = useI18n()
  const reservationsFetcher = useCallback(() => listAdminReservations(), [])
  const propertiesFetcher = useCallback(() => listProperties(), [])
  const reservations = useAsync(reservationsFetcher)
  const properties = useAsync(propertiesFetcher)

  const [propertyId, setPropertyId] = useState('')
  const [guestName, setGuestName] = useState('')
  const [guestEmail, setGuestEmail] = useState('')
  const [checkIn, setCheckIn] = useState('')
  const [checkOut, setCheckOut] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<unknown>(null)

  const propertyOptions = properties.data ?? []
  const selectedProperty = propertyId || propertyOptions[0]?.id || ''

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedProperty) return
    setBusy(true)
    setActionError(null)
    try {
      await createReservation({
        property_id: selectedProperty,
        guest_name: guestName.trim(),
        guest_email: guestEmail.trim(),
        check_in: checkIn,
        check_out: checkOut,
      })
      setGuestName('')
      setGuestEmail('')
      setCheckIn('')
      setCheckOut('')
      reservations.reload()
    } catch (e) {
      setActionError(e)
    } finally {
      setBusy(false)
    }
  }

  const cancel = async (id: string) => {
    setActionError(null)
    try {
      await cancelReservation(id)
      reservations.reload()
    } catch (e) {
      setActionError(e)
    }
  }

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.admin.sectionReservations}</h2>
      <ErrorNote error={reservations.error ?? properties.error ?? actionError} />
      {reservations.loading && <p className="muted">{m.admin.loading}</p>}
      {reservations.data && reservations.data.length === 0 && (
        <EmptyState>{m.admin.reservationsEmpty}</EmptyState>
      )}

      {reservations.data && reservations.data.length > 0 && (
        <div className="table-scroll">
          <table className="table table--cards">
            <thead>
              <tr>
                <th>{m.admin.guestName}</th>
                <th>{m.detail.property}</th>
                <th>{m.admin.checkIn}</th>
                <th>{m.admin.checkOut}</th>
                <th>{m.admin.status}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {reservations.data.map((r) => (
                <tr key={r.id}>
                  <td data-label={m.admin.guestName}>
                    <bdi>{r.guest_name}</bdi>
                  </td>
                  <td data-label={m.detail.property}>
                    <bdi>{r.property_name}</bdi>
                  </td>
                  <td data-label={m.admin.checkIn}>{formatDate(r.check_in)}</td>
                  <td data-label={m.admin.checkOut}>{formatDate(r.check_out)}</td>
                  <td data-label={m.admin.status}>
                    {reservationStatusLabel(m, r.status)}
                  </td>
                  <td className="cell-actions">
                    {r.status !== 'cancelled' && (
                      <button
                        type="button"
                        className="btn btn--sm btn--danger"
                        onClick={() => cancel(r.id)}
                      >
                        {m.admin.cancelReservation}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <form className="inline-form form-grid" onSubmit={submit}>
        <Field label={m.detail.property}>
          {(id) => (
            <select
              id={id}
              className="input"
              value={selectedProperty}
              onChange={(e) => setPropertyId(e.target.value)}
            >
              {propertyOptions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={m.admin.guestName}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="auto"
              required
              minLength={2}
              value={guestName}
              onChange={(e) => setGuestName(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.guestEmail}>
          {(id) => (
            <input
              id={id}
              className="input"
              dir="ltr"
              type="email"
              value={guestEmail}
              onChange={(e) => setGuestEmail(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.checkIn}>
          {(id) => (
            <input
              id={id}
              className="input"
              type="date"
              required
              value={checkIn}
              onChange={(e) => setCheckIn(e.target.value)}
            />
          )}
        </Field>
        <Field label={m.admin.checkOut}>
          {(id) => (
            <input
              id={id}
              className="input"
              type="date"
              required
              min={checkIn || undefined}
              value={checkOut}
              onChange={(e) => setCheckOut(e.target.value)}
            />
          )}
        </Field>
        <div className="form-actions">
          <button
            type="submit"
            className="btn btn--primary"
            disabled={busy || !selectedProperty}
          >
            {m.admin.addReservation}
          </button>
        </div>
      </form>
    </section>
  )
}
