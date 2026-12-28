import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import LoadError from '../../components/LoadError'
import { LoadingView, MessageView } from '../../components/StatusView'
import { motionPicture } from '../../components/motionPicture'
import { getMotion } from './contentDetail'
import { useLoad } from '../../services/useLoad'
import styles from './ContentPage.module.css'

function MotionVideo({ videoUrl, captionsUrl, picture }: {
  videoUrl: string | null
  captionsUrl?: string | null
  picture: string
}) {
  const { t } = useTranslation()
  const [videoFailed, setVideoFailed] = useState(false)
  const [captionsFailed, setCaptionsFailed] = useState(false)

  const watchCaptions = useCallback((track: HTMLTrackElement | null) => {
    if (!track) return
    const onError = () => setCaptionsFailed(true)
    track.addEventListener('error', onError)
    return () => track.removeEventListener('error', onError)
  }, [])

  if (!videoUrl || videoFailed) {
    return (
      <>
        <img src={picture} alt="" />
        <p role={videoFailed ? 'status' : undefined}>
          {t(videoFailed ? 'content.videoError' : 'content.videoUnavailable')}
        </p>
      </>
    )
  }

  return (
    <>
      <video controls preload="metadata" crossOrigin={captionsUrl ? 'anonymous' : undefined}
        src={videoUrl} aria-label={t('page.video')}
        onError={(event) => { if (event.target === event.currentTarget) setVideoFailed(true) }}>
        {captionsUrl && <track kind="captions" src={captionsUrl} srcLang="en"
          label={t('content.englishCaptions')} ref={watchCaptions} />}
      </video>
      {captionsFailed && <p role="status">{t('content.captionsError')}</p>}
    </>
  )
}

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

  const { motionId: id, name, apparatus, videoUrl, captionsUrl, englishScript, source } = motion.data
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
      <MotionVideo key={videoUrl ?? ''} videoUrl={videoUrl} captionsUrl={captionsUrl}
        picture={motionPicture[apparatus]} />
      {englishScript && (
        <section>
          <h2>{t('content.englishScript')}</h2>
          <p className={styles.script} lang="en">{englishScript}</p>
        </section>
      )}
      <Link to={`/practice/record/${encodeURIComponent(id)}`}>{t('nav.practice')} ›</Link>
    </section>
  )
}

export default function ContentDetailPage() {
  const { motionId } = useParams()
  return motionId ? <ContentDetail key={motionId} motionId={motionId} /> : null
}
