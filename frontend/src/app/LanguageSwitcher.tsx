import { useI18n } from '../i18n'

/** Each option is labeled in its own language, so it is always readable. */
export function LanguageSwitcher() {
  const { locale, setLocale } = useI18n()
  return (
    <div className="lang-toggle">
      <button
        type="button"
        aria-pressed={locale === 'en'}
        onClick={() => setLocale('en')}
        lang="en"
      >
        English
      </button>
      <button
        type="button"
        aria-pressed={locale === 'ar'}
        onClick={() => setLocale('ar')}
        lang="ar"
      >
        العربية
      </button>
    </div>
  )
}
