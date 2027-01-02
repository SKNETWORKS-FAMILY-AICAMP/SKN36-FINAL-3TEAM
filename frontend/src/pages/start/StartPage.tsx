import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import Notice from '../../components/Notice'
import RingRingScene from '../../components/RingRingScene'
import { useSession } from '../../session/context'
import styles from './StartPage.module.css'

export default function StartPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { state } = useSession()

  return (
    <div className={styles.page}>
      <div className={styles.stage}>
        <RingRingScene motion="start" size={228} bubble={<span lang="en">“Inhale for five counts.”</span>} />
      </div>
      {state.status === 'guest' && state.notice && <Notice>{t(`start.${state.notice}`)}</Notice>}
      <div className={styles.text}>
        <h1>{t('page.start')}</h1>
        <p>{t('start.description')}</p>
      </div>
      <Button onClick={() => void navigate('/login')}>{t('start.action')}</Button>
    </div>
  )
}
