import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import Button from '../../components/Button'
import button from '../../components/Button.module.css'
import LoadError from '../../components/LoadError'
import RingRingScene from '../../components/RingRingScene'
import { LoadingView, MessageView } from '../../components/StatusView'
import { motionPicture } from '../../components/motionPicture'
import { getMotion } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import styles from './ContentPage.module.css'
import { useVideoStatus } from './useVideoStatus'

function MotionVideo({ videoUrl, captionsUrl, picture }: {
  videoUrl: string | null
  captionsUrl?: string | null
  /** 영상이 없을 때 대신 보여 주는 그림 */
  picture: string
}) {
  const { t } = useTranslation()
  const { videoFailed, captionsFailed, onVideoError, watchCaptions } = useVideoStatus()

  if (!videoUrl || videoFailed) {
    return (
      <>
        <img src={picture} alt="" />
        <p className={styles.source} role={videoFailed ? 'status' : undefined}>
          {t(videoFailed ? 'content.videoError' : 'content.videoUnavailable')}
        </p>
      </>
    )
  }

  return (
    <>
      <video controls playsInline preload="metadata" crossOrigin={captionsUrl ? 'anonymous' : undefined}
        src={videoUrl} aria-label={t('page.video')}
        onError={onVideoError}>
        {captionsUrl && <track kind="captions" src={captionsUrl} srcLang="en"
          label={t('content.englishCaptions')} ref={watchCaptions} />}
      </video>
      {captionsFailed && <p className={styles.source} role="status">{t('content.captionsError')}</p>}
    </>
  )
}

function ContentDetail({ motionId }: { motionId: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const loadMotion = useCallback(() => getMotion(motionId), [motionId])
  const motion = useLoad(loadMotion)

  if (motion.status === 'loading') return <LoadingView />
  if (motion.status === 'error') {
    if (motion.code === 'NOT_FOUND') {
      return (
        <MessageView
          kind="empty"
          heading="h1"
          picture={<RingRingScene motion="noResult" />}
          title={t('record.notFound')}
          action={<Button onClick={() => void navigate('/content')}>{t('content.seeAll')}</Button>}
        />
      )
    }
    return <LoadError code={motion.code} onRetry={motion.reload} picture={<RingRingScene motion="contentsError" />} />
  }

  const { motionId: id, name, apparatus, videoUrl, captionsUrl, englishScript, source } = motion.data
  return (
    <section className={`${styles.detail} narrow`}>
      <div>
        <MotionVideo key={videoUrl ?? ''} videoUrl={videoUrl} captionsUrl={captionsUrl} picture={motionPicture[apparatus]} />
      </div>
      <div>
        <h1>{name}</h1>
        <p className={styles.source}>
          {t(`apparatus.${apparatus}`)}
          {source && ` · ${t('content.source')}: ${source.title} · ${source.edition} · ${t('content.pages', {
            pages: source.pageStart === source.pageEnd
              ? String(source.pageStart)
              : `${source.pageStart}–${source.pageEnd}`,
          })}`}
        </p>
      </div>
      {englishScript && (
        <section className="card">
          <h2>{t('content.englishScript')}</h2>
          <p className={`${styles.script} user-text`} lang="en">{englishScript}</p>
        </section>
      )}
      <Link className={`${button.button} ${button.primary}`} to={`/practice/record/${encodeURIComponent(id)}`}>
        {t('content.practise')}
      </Link>
    </section>
  )
}

export default function ContentDetailPage() {
  const { motionId } = useParams()
  return motionId ? <ContentDetail key={motionId} motionId={motionId} /> : null
}
