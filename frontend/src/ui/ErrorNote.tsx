import { useI18n, errorMessage } from '../i18n'

export function ErrorNote({ error }: { error: unknown }) {
  const { m } = useI18n()
  if (!error) return null
  return (
    <p className="error-note" role="alert">
      {errorMessage(m, error)}
    </p>
  )
}
