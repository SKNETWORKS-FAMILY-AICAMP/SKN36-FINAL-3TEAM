import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { languages, type Language } from '../i18n'
import { useSession } from '../session/context'
import Icon from './Icon'
import styles from './LanguageSelect.module.css'

export default function LanguageSelect() {
  const { t, i18n } = useTranslation()
  const { setLanguage } = useSession()
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  async function handleChange(language: Language) {
    setSaving(true)
    setFailed(false)
    try {
      await setLanguage(language)
    } catch {
      setFailed(true)
    }
    setSaving(false)
  }

  return (
    <div>
      <label className={styles.language}>
        <Icon name="globe" size={20} />
        <span className="visually-hidden">{t('language.label')}</span>
        <select
          value={i18n.language}
          disabled={saving}
          onChange={(event) => void handleChange(event.target.value as Language)}
        >
          {languages.map(({ code, name }) => (
            <option key={code} value={code}>{name}</option>
          ))}
        </select>
      </label>
      {failed && <p className={styles.error} role="alert">{t('language.error')}</p>}
    </div>
  )
}
