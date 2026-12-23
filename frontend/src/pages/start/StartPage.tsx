import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import studio from '../../assets/studio.svg'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import { useSession } from '../../session/context'
import styles from './StartPage.module.css'

const features = [
  { icon: 'book', titleKey: 'start.learn', descriptionKey: 'start.learnDescription' },
  { icon: 'mic', titleKey: 'start.practise', descriptionKey: 'start.practiseDescription' },
  { icon: 'check', titleKey: 'start.improve', descriptionKey: 'start.improveDescription' },
] as const

export default function StartPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { state } = useSession()

  return (
    <>
      <img className={styles.picture} src={studio} alt="" />
      <div className={styles.sheet}>
        {state.status === 'guest' && state.notice && <Notice>{t(`start.${state.notice}`)}</Notice>}
        <h1>{t('page.start')}</h1>
        <p className={styles.description}>{t('start.description')}</p>
        <ul className={styles.features}>
          {features.map(({ icon, titleKey, descriptionKey }) => (
            <li key={icon}>
              <span className={styles.icon}><Icon name={icon} size={22} /></span>
              <div>
                <strong>{t(titleKey)}</strong>
                <p>{t(descriptionKey)}</p>
              </div>
            </li>
          ))}
        </ul>
        <Button className={styles.action} onClick={() => void navigate('/login')}>
          {t('start.action')}
          <span aria-hidden="true">→</span>
        </Button>
      </div>
    </>
  )
}
