import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import LoadError from '../../components/LoadError'
import { LoadingView, MessageView } from '../../components/StatusView'
import { motionPicture } from '../../components/motionPicture'
import { getMotion } from './contentDetail'
import { useLoad } from '../../services/useLoad'
import styles from './ContentPage.module.css'

function ContentDetail({ motionId }: { motionId: string }) {
  const { t } = useTranslation()
  const loadMotion = useCallback(() => getMotion(motionId), [motionId])
  const motion = useLoad(loadMotion)

  if (motion.status === 'loading') return <LoadingView />
  if (motion.status === 'error') {
    if (motion.code === 'NOT_FOUND') {
      return <MessageView kind="empty" title={t('page.notFound')} />
    }
    return <LoadError code={motion.code} onRetry={motion.reload} />
  }

  const { motionId: id, name, apparatus, videoUrl, source } = motion.data
  return (
    <section className={styles.detail}>
      <h1>{name}</h1>
      <p>{t(`apparatus.${apparatus}`)}</p>
      {source && (
        <p>
          {t('content.source')}: {source.title} · {source.edition} · {t('content.pages', {
            pages: source.pageStart === source.pageEnd
              ? String(source.pageStart)
              : `${source.pageStart}–${source.pageEnd}`,
          })}
        </p>
      )}
      {videoUrl ? (
        <video controls preload="metadata" src={videoUrl} aria-label={t('page.video')} />
      ) : (
        <img src={motionPicture[apparatus]} alt="" />
      )}
      <Link to={`/practice/record/${encodeURIComponent(id)}`}>{t('nav.practice')} ›</Link>
    </section>
  )
}

export default function ContentDetailPage() {
  const { motionId } = useParams()
  return motionId ? <ContentDetail key={motionId} motionId={motionId} /> : null
}
