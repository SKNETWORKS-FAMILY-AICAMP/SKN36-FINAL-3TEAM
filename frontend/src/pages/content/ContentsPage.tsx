import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import LoadError from '../../components/LoadError'
import { LoadingView, MessageView } from '../../components/StatusView'
import { motionPicture } from '../../components/motionPicture'
import { getMotions } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import styles from './ContentPage.module.css'

export default function ContentsPage() {
  const { t } = useTranslation()
  const motions = useLoad(getMotions)

  function renderMotions() {
    if (motions.status === 'loading') return <LoadingView />
    if (motions.status === 'error') {
      return <LoadError preparing code={motions.code} onRetry={motions.reload} />
    }
    if (motions.data.length === 0) return <MessageView kind="empty" title={t('practice.empty')} />
    return (
      <ul className={styles.list}>
        {motions.data.map(({ motionId, name, apparatus }) => (
          <li key={motionId}>
            <Link className={styles.card} to={`/content/${encodeURIComponent(motionId)}`}>
              <img src={motionPicture[apparatus]} alt="" />
              <div>
                <strong>{name}</strong>
                <div>{t(`apparatus.${apparatus}`)}</div>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <>
      <h1>{t('nav.content')}</h1>
      {renderMotions()}
    </>
  )
}
