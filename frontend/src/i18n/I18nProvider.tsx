import {
  createContext,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { en, type Messages } from './messages'
import { ar } from './ar'

export type Locale = 'en' | 'ar'

const LOCALE_KEY = 'aita.locale'

/**
 * Latin digits in both locales: case ids, times and reservation codes sit
 * next to Latin-script identifiers, and mixed digit systems read badly.
 * Flip this constant to 'ar' to get Arabic-Indic digits everywhere.
 */
const ARABIC_FORMAT_LOCALE = 'ar-u-nu-latn'

const CATALOGS: Record<Locale, Messages> = { en, ar }

interface I18n {
  locale: Locale
  dir: 'ltr' | 'rtl'
  m: Messages
  setLocale: (locale: Locale) => void
  /** For date-only strings (YYYY-MM-DD) and datetimes without a time of day. */
  formatDate: (iso: string | null | undefined) => string
  formatDateTime: (iso: string | null | undefined) => string
  formatTime: (iso: string | null | undefined) => string
}

const I18nContext = createContext<I18n | null>(null)

function initialLocale(): Locale {
  try {
    const stored = localStorage.getItem(LOCALE_KEY)
    if (stored === 'ar' || stored === 'en') return stored
  } catch {
    /* storage unavailable: fall through to the browser language */
  }
  return navigator.language.toLowerCase().startsWith('ar') ? 'ar' : 'en'
}

/**
 * `new Date('2026-03-01')` is parsed as UTC midnight and can render as the
 * previous day in western timezones. Date-only strings are parsed by
 * components instead; anything with a time keeps native parsing.
 */
function parseIso(iso: string): Date | null {
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso)
  const date = dateOnly
    ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3]))
    : new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale)

  useLayoutEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr'
    document.title = CATALOGS[locale].app.name
  }, [locale])

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next)
    try {
      localStorage.setItem(LOCALE_KEY, next)
    } catch {
      /* storage unavailable: the choice just does not persist */
    }
  }, [])

  const value = useMemo<I18n>(() => {
    const formatLocale = locale === 'ar' ? ARABIC_FORMAT_LOCALE : 'en'
    const dateFmt = new Intl.DateTimeFormat(formatLocale, { dateStyle: 'medium' })
    const dateTimeFmt = new Intl.DateTimeFormat(formatLocale, {
      dateStyle: 'medium',
      timeStyle: 'short',
    })
    const timeFmt = new Intl.DateTimeFormat(formatLocale, { timeStyle: 'short' })
    const format = (fmt: Intl.DateTimeFormat) => (iso: string | null | undefined) => {
      if (!iso) return '—'
      const date = parseIso(iso)
      return date ? fmt.format(date) : '—'
    }
    return {
      locale,
      dir: locale === 'ar' ? 'rtl' : 'ltr',
      m: CATALOGS[locale],
      setLocale,
      formatDate: format(dateFmt),
      formatDateTime: format(dateTimeFmt),
      formatTime: format(timeFmt),
    }
  }, [locale, setLocale])

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n(): I18n {
  const ctx = useContext(I18nContext)
  if (!ctx) throw new Error('useI18n must be used inside I18nProvider')
  return ctx
}
