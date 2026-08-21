import { ApiError } from '../api/client'
import type { Messages } from './messages'

/**
 * A failure becomes a sentence in the user's language. The machine-readable
 * `signal` is the key; the server's English prose is only a fallback for
 * signals this bundle does not know.
 */
export function errorMessage(m: Messages, error: unknown): string {
  if (error instanceof ApiError) {
    const known = (m.errors as Record<string, string>)[error.signal]
    if (known) return known
    if (error.message) return error.message
    return m.errors.HTTP_ERROR
  }
  if (error instanceof TypeError) return m.errors.HTTP_ERROR
  if (error instanceof Error && error.message) return error.message
  return m.errors.INTERNAL_ERROR
}
