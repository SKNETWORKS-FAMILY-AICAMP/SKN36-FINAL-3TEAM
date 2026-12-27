import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Icon from '../../components/Icon'
import LanguageSelect from '../../components/LanguageSelect'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getErrorCode } from '../../services/api/client'
import { useSession } from '../../session/context'
import RecordingConsentCard from './RecordingConsentCard'
import styles from './SettingsPage.module.css'

export default function SettingsPage() {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const { state, signOut } = useSession()
  const [signingOut, setSigningOut] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)
  const user = state.status === 'member' ? state.info.user : null

  async function handleSignOut() {
    setSigningOut(true)
    setErrorCode(null)
    try {
      await signOut()
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setSigningOut(false)
    }
  }

  return (
    <div className={styles.page}>
      <PageTitle>{t('page.settings')}</PageTitle>

      {/* TODO(PENDING): 회원 상태 응답에 이메일을 넣기로 정해지면 이름 아래에 표시 */}
      <div className={`${styles.card} ${styles.profile}`}>
        <span className={styles.avatar}><Icon name="user" /></span>
        <div>
          <strong>{user?.displayName}</strong>
          <p>{t(user?.loginMethod === 'google' ? 'settings.googleMember' : 'settings.upMember')}</p>
        </div>
      </div>

      <h2>{t('settings.preferences')}</h2>
      <div className={`${styles.card} ${styles.language}`}>
        <strong aria-hidden="true">{t('language.label')}</strong>
        <LanguageSelect />
      </div>

      <h2>{t('page.recordingConsent')}</h2>
      <RecordingConsentCard />

      <ul className={styles.links}>
        <li>
          <Link to="/my/inquiries">
            <Icon name="mail" size={22} />
            <span>{t('inquiry.title')}</span>
            <Icon name="chevron" size={20} />
          </Link>
        </li>
        <li>
          <Link to="/help">
            <Icon name="mail" size={22} />
            <span>{t('page.help')}</span>
            <Icon name="chevron" size={20} />
          </Link>
        </li>
        <li>
          <button type="button" disabled={signingOut} onClick={() => void handleSignOut()}>
            <Icon name="signOut" size={22} />
            <span>{t('action.signOut')}</span>
          </button>
        </li>
        <li>
          <Link to="/settings/delete-account">
            <Icon name="trash" size={22} />
            <span className={styles.danger}>{t('page.deleteAccount')}</span>
            <Icon name="chevron" size={20} />
          </Link>
        </li>
      </ul>
      {errorCode && <Notice kind="alert">{toMessage(errorCode)}</Notice>}
    </div>
  )
}
