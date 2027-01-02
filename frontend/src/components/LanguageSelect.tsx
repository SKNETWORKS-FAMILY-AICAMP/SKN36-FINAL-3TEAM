import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { languages, type Language } from '../i18n'
import { useSession } from '../session/context'
import Icon from './Icon'
import styles from './LanguageSelect.module.css'

/** children을 넣으면 그 안을 누르는 곳으로 씁니다. asButtons: 시작 화면처럼 세 언어를 버튼으로 바로 보여 줍니다. */
export default function LanguageSelect({ asButtons = false, children }: { asButtons?: boolean; children?: ReactNode }) {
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
      {asButtons ? (
        <div className={styles.buttons} role="group" aria-label={t('language.label')}>
          {languages.map(({ code, name }) => (
            <button
              key={code}
              type="button"
              lang={code}
              aria-pressed={code === i18n.language}
              disabled={saving}
              onClick={() => void handleChange(code)}
            >
              {name}
            </button>
          ))}
        </div>
      ) : (
        <label className={children ? styles.custom : styles.language}>
          {children ?? <Icon name="globe" size={20} />}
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
      )}
      {failed && <p className={styles.error} role="alert">{t('language.error')}</p>}
    </div>
  )
}
