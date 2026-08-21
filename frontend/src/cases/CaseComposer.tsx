import { useCallback, useState, type FormEvent } from 'react'
import {
  createCase,
  listReservations,
  type Channel,
} from '../api/client'
import { useAsync } from '../hooks/useAsync'
import { useI18n, channelLabel } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'

const CHANNELS: Channel[] = ['app', 'email', 'sms', 'whatsapp']

/**
 * Files a new guest message against whichever reservation is selected.
 * The sample buttons only fill the message box — they carry no record ids,
 * so they work against any dataset.
 */
export function CaseComposer({
  disabled,
  onCreated,
}: {
  disabled: boolean
  onCreated: (caseId: string) => void
}) {
  const { m, formatDate } = useI18n()
  const fetcher = useCallback(() => listReservations(), [])
  const reservations = useAsync(fetcher)

  const [reservationId, setReservationId] = useState('')
  const [channel, setChannel] = useState<Channel>('app')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  // Stored as a kind, not a rendered string, so it survives a locale switch.
  const [notice, setNotice] = useState<'created' | 'deduplicated' | null>(null)

  const options = reservations.data ?? []
  const selected = reservationId || options[0]?.id || ''

  const templates = [
    { label: m.cases.templateWifi, body: m.cases.templateWifiBody },
    { label: m.cases.templateLateCheckout, body: m.cases.templateLateCheckoutBody },
    { label: m.cases.templateUrgent, body: m.cases.templateUrgentBody },
  ]

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!selected || !message.trim()) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const result = await createCase({
        reservation_id: selected,
        message: message.trim(),
        channel,
      })
      setNotice(result.deduplicated ? 'deduplicated' : 'created')
      if (!result.deduplicated) setMessage('')
      onCreated(result.case_id)
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card stack stack--tight" onSubmit={submit}>
      <h2 className="card-title">{m.cases.composerTitle}</h2>

      {reservations.error ? (
        <ErrorNote error={reservations.error} />
      ) : options.length === 0 && !reservations.loading ? (
        <p className="muted">{m.cases.noReservations}</p>
      ) : (
        <>
          <Field label={m.cases.reservation}>
            {(id) => (
              <select
                id={id}
                className="input"
                value={selected}
                onChange={(e) => setReservationId(e.target.value)}
              >
                {options.map((r) => (
                  <option key={r.id} value={r.id}>
                    {m.cases.reservationOption(r.guest_name, r.property_name)}
                    {r.check_in ? ` · ⁨${formatDate(r.check_in)}⁩` : ''}
                  </option>
                ))}
              </select>
            )}
          </Field>

          <Field label={m.cases.channel}>
            {(id) => (
              <select
                id={id}
                className="input"
                value={channel}
                onChange={(e) => setChannel(e.target.value as Channel)}
              >
                {CHANNELS.map((c) => (
                  <option key={c} value={c}>
                    {channelLabel(m, c)}
                  </option>
                ))}
              </select>
            )}
          </Field>

          <Field label={m.cases.message}>
            {(id) => (
              <textarea
                id={id}
                className="input"
                dir="auto"
                placeholder={m.cases.messagePlaceholder}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                required
              />
            )}
          </Field>

          <div className="cluster">
            <span className="muted">{m.cases.templatesLabel}</span>
            {templates.map((t) => (
              <button
                key={t.label}
                type="button"
                className="btn btn--sm"
                onClick={() => setMessage(t.body)}
              >
                {t.label}
              </button>
            ))}
          </div>

          <ErrorNote error={error} />
          {notice && <p className="success-note">{m.cases[notice]}</p>}

          <div className="form-actions">
            <button
              type="submit"
              className="btn btn--primary"
              disabled={busy || disabled || !selected}
            >
              {busy ? m.cases.sending : m.cases.send}
            </button>
          </div>
        </>
      )}
    </form>
  )
}
