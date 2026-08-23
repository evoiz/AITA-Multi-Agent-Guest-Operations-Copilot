import { useEffect, useState } from 'react'

/**
 * Widths at which the layout changes shape. These MUST stay in step with the
 * `@media` blocks in `styles/layout.css` and `styles/components.css` — the
 * CSS restacks the grid, the JS swaps what gets rendered, and the two
 * disagreeing shows up as a pane that is present but invisible.
 */
export const BREAKPOINT = {
  /** Cases area drops to one column (layout.css `.cases-grid`). */
  casesStack: '(max-width: 56rem)',
  /** Phone shape: header menu, tables as cards (components.css). */
  phone: '(max-width: 48rem)',
} as const

/** True while the media query matches; re-renders when that flips. */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(
    () => window.matchMedia(query).matches,
  )

  useEffect(() => {
    const list = window.matchMedia(query)
    // Resizing across the breakpoint between render and subscribe would
    // otherwise leave the stale initial value in place.
    setMatches(list.matches)
    const onChange = (e: MediaQueryListEvent) => setMatches(e.matches)
    list.addEventListener('change', onChange)
    return () => list.removeEventListener('change', onChange)
  }, [query])

  return matches
}
