import { useEffect, useState } from 'react'
import {
  ApiError,
  createCase,
  listReservations,
  type ReservationOption,
} from '../api/client'

/** The three required scenarios, one click each — this is how a reviewer
 * exercises the system without composing messages by hand. */
const PRESETS = [
  {
    label: 'Wi-Fi question',
    reservation: 'res-0001',
    message: 'Hi! Could you send me the wifi password for the villa?',
  },
  {
    label: 'Early check-in',
    reservation: 'res-0002',
    message: 'Our flight arrives early. Can we check in at 1:00 PM?',
  },
  {
    label: 'Safety issue',
    reservation: 'res-0003',
    message: 'There is a strong smell of gas in the kitchen!',
  },
]

export function NewCaseForm({ onCreated }: { onCreated: (id: string) => void }) {
  const [reservations, setReservations] = useState<ReservationOption[]>([])
  const [reservationId, setReservationId] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  useEffect(() => {
    listReservations()
      .then((rows) => {
        setReservations(rows)
        setReservationId((current) => current || rows[0]?.id || '')
      })
      .catch((e) =>
        setError(e instanceof ApiError ? e.message : 'Cannot load reservations'),
      )
  }, [])

  const send = async (reservation: string, body: string) => {
    setBusy(true)
    setError(null)
    setNote(null)
    try {
      const result = await createCase({ reservation_id: reservation, message: body })
      setNote(
        result.deduplicated
          ? 'That exact message already exists — showing the original case (no duplicate was created).'
          : 'Case created; the workflow is running.',
      )
      onCreated(result.case_id)
    } catch (e) {
      setError(e instanceof ApiError ? `${e.signal}: ${e.message}` : 'Request failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Simulate an inbound guest message</h2>
      </header>

      <div className="presets">
        {PRESETS.map((preset) => (
          <button
            key={preset.label}
            className="btn btn-small"
            disabled={busy}
            onClick={() => send(preset.reservation, preset.message)}
          >
            {preset.label}
          </button>
        ))}
      </div>

      <form
        className="new-case"
        onSubmit={(e) => {
          e.preventDefault()
          if (reservationId && message.trim()) send(reservationId, message.trim())
        }}
      >
        <select
          value={reservationId}
          onChange={(e) => setReservationId(e.target.value)}
          disabled={reservations.length === 0}
        >
          {reservations.length === 0 && <option value="">No reservations seeded</option>}
          {reservations.map((r) => (
            <option key={r.id} value={r.id}>
              {r.guest_name} · {r.property_name}
            </option>
          ))}
        </select>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder="Type the guest's message…"
          rows={2}
        />
        <button
          className="btn btn-primary"
          type="submit"
          disabled={busy || !reservationId || message.trim().length === 0}
        >
          {busy ? 'Sending…' : 'Ingest'}
        </button>
      </form>

      {note && <p className="state state-ok">{note}</p>}
      {error && <p className="state state-error">{error}</p>}
    </section>
  )
}
