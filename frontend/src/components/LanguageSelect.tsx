import { useTranslation } from 'react-i18next'
import { changeLanguage, languages, type Language } from '../i18n'
import Icon from './Icon'
import styles from './LanguageSelect.module.css'

// TODO(INTEGRATION): 기기에만 저장. PATCH /me/settings가 만들어지면 로그인한 회원은 서버에도 저장
export default function LanguageSelect() {
  const { t, i18n } = useTranslation()

  return (
    <label className={styles.language}>
      <Icon name="globe" size={20} />
      <span className="visually-hidden">{t('language.label')}</span>
      <select
        value={i18n.language}
        onChange={(event) => void changeLanguage(event.target.value as Language)}
      >
        {languages.map(({ code, name }) => (
          <option key={code} value={code}>{name}</option>
        ))}
      </select>
    </label>
  )
}
