import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Icon, { type IconName } from '../../components/Icon'
import LanguageSelect from '../../components/LanguageSelect'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import { RingRingFace } from '../../components/RingRing/RingRing'
import { useErrorMessage } from '../../components/useErrorMessage'
import { useSignOut } from '../../components/useSignOut'
import { languages } from '../../i18n'
import { useSession } from '../../session/context'
import RecordingConsentCard from './RecordingConsentCard'
import styles from './SettingsPage.module.css'

const links = [
  { to: '/my/history', icon: 'book', labelKey: 'page.history', detailKey: 'settings.historyDetail' },
  { to: '/help', icon: 'document', labelKey: 'page.help', detailKey: 'settings.helpDetail' },
] as const

/** 그림, 이름, 작은 설명이 있는 한 줄 */
function Row({ icon, label, detail, arrow = true }: { icon: IconName; label: string; detail: string; arrow?: boolean }) {
  return (
    <span className={styles.row}>
      <span className={styles.icon}><Icon name={icon} size={20} /></span>
      <span className={styles.label}><strong>{label}</strong><small>{detail}</small></span>
      {arrow && <Icon name="chevron" size={20} />}
    </span>
  )
}

export default function SettingsPage() {
  const { t, i18n } = useTranslation()
  const toMessage = useErrorMessage()
  const { state, signOut } = useSession()
  const { signingOut, errorCode, startSignOut } = useSignOut(signOut)
  const user = state.status === 'member' ? state.info.user : null

  const memberType = t(user?.loginMethod === 'google' ? 'settings.googleMember' : 'settings.upMember')

  return (
    <div className={`${styles.page} narrow`}>
      <PageTitle hidden>{t('page.settings')}</PageTitle>

      {/* TODO(PENDING): 회원 상태 응답에 이메일을 넣기로 정해지면 이름 아래에 표시 */}
      <div className={styles.profile}>
        <span className={styles.avatar}><RingRingFace size={52} /></span>
        <div>
          <strong>{user?.displayName}</strong>
          <p>{memberType}</p>
        </div>
      </div>

      <ul className={`${styles.list} card`}>
        <li>
          <LanguageSelect>
            <Row
              icon="globe"
              label={t('language.label')}
              detail={languages.find(({ code }) => code === i18n.language)?.name ?? ''}
            />
          </LanguageSelect>
        </li>
        {/* TODO(PENDING): 계정 정보 화면이 정해지면 링크로 변경 */}
        <li><Row icon="user" label={t('settings.account')} detail={memberType} arrow={false} /></li>
        <li>
          <details>
            <summary><Row icon="mic" label={t('page.recordingConsent')} detail={t('settings.consentDetail')} /></summary>
            <RecordingConsentCard />
          </details>
        </li>
      </ul>

      <ul className={`${styles.list} card`}>
        {links.map(({ to, icon, labelKey, detailKey }) => (
          <li key={to}><Link to={to}><Row icon={icon} label={t(labelKey)} detail={t(detailKey)} /></Link></li>
        ))}
        <li>
          <button type="button" disabled={signingOut} onClick={startSignOut}>
            <Row icon="lock" label={t('action.signOut')} detail={t('settings.signOutDetail')} />
          </button>
        </li>
      </ul>
      {errorCode && <Notice kind="alert">{toMessage(errorCode)}</Notice>}
      <Link className={styles.leave} to="/settings/delete-account">{t('page.deleteAccount')}</Link>
    </div>
  )
}
