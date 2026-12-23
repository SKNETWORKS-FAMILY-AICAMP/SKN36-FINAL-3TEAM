import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import LoadError from '../../components/LoadError'
import { LoadingView, MessageView } from '../../components/StatusView'
import { motionPicture } from '../../components/motionPicture'
import { getMotions } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import { apparatuses } from '../../types/content'
import styles from './PracticePage.module.css'

export default function PracticePage() {
  const { t } = useTranslation()
  const [searchParams, setSearchParams] = useSearchParams()
  const motions = useLoad(getMotions)
  // 녹음 화면에서 돌아와도 고른 기구가 남도록 주소에 둡니다.
  const selected = searchParams.get('apparatus') === 'reformer' ? 'reformer' : 'mat'

  function renderMotions() {
    if (motions.status === 'loading') return <LoadingView />
    if (motions.status === 'error') return <LoadError preparing code={motions.code} onRetry={motions.reload} />

    const items = motions.data.filter(({ apparatus }) => apparatus === selected)
    if (items.length === 0) return <MessageView kind="empty" title={t('practice.empty')} />
    return (
      <ul className={styles.list}>
        {items.map(({ motionId, name, apparatus }) => (
          <li key={motionId}>
            <Link to={`/practice/record/${encodeURIComponent(motionId)}`}>
              <img src={motionPicture[apparatus]} alt="" />
              <span className={styles.text}>
                <strong>{name}</strong>
                <span>{t('practice.select')} ›</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <>
      <h1>{t('nav.practice')}</h1>
      <div className={styles.tabs}>
        {apparatuses.map((apparatus) => (
          <button
            key={apparatus}
            type="button"
            aria-pressed={apparatus === selected}
            onClick={() => setSearchParams({ apparatus }, { replace: true })}
          >
            {t(`apparatus.${apparatus}`)}
          </button>
        ))}
      </div>
      <h2 className={styles.heading}>{t('practice.choose')}</h2>
      {renderMotions()}
    </>
  )
}
