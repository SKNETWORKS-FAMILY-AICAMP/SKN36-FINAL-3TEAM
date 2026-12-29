import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import { LoadingView, MessageView } from '../../components/StatusView'
import { useDateFormat } from '../../components/format'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getErrorCode } from '../../services/api/client'
import { getAttempts } from '../../services/api/practice'
import { useLoad } from '../../services/useLoad'
import { onStopSound } from '../../session/stopSound'
import type { Motion } from '../../types/content'
import type { AttemptList, AttemptSummary } from '../../types/practice'
import styles from './HistoryPage.module.css'
import PlayButton from './PlayButton'
import { useAttemptText } from './attemptText'
import { feedbackReady, getFeedbackPath } from './feedback'
import { useMotions } from './useMotions'
import { useRecordingPlayer } from './useRecordingPlayer'

const PAGE_SIZE = 20

const loadHistory = () => getAttempts(1, PAGE_SIZE)

export default function HistoryPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const history = useLoad(loadHistory)
  const motions = useMotions()

  // 동의를 철회하면 재생할 수 있는 녹음이 달라지므로 목록을 다시 받습니다.
  const { reload } = history
  useEffect(() => onStopSound(reload), [reload])

  function renderContent() {
    if (history.status === 'loading') return <LoadingView />
    if (history.status === 'error') return <LoadError code={history.code} onRetry={history.reload} />
    if (history.data.total === 0) {
      return (
        <MessageView
          kind="empty"
          title={t('history.emptyTitle')}
          description={t('history.emptyDescription')}
          action={<Button onClick={() => void navigate('/practice')}>{t('my.firstAction')}</Button>}
        />
      )
    }
    return <AttemptCards first={history.data} motions={motions.items} />
  }

  return (
    <>
      <PageTitle>{t('page.history')}</PageTitle>
      {renderContent()}
    </>
  )
}

function AttemptCards({ first, motions }: { first: AttemptList; motions: Motion[] | null }) {
  const { t } = useTranslation()
  const toText = useAttemptText(motions)
  const toDate = useDateFormat()
  const toMessage = useErrorMessage()
  const [attempts, setAttempts] = useState<AttemptSummary[]>(first.items)
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(first.total)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<{ attemptId?: string; message: string } | null>(null)
  const { player, play, stop } = useRecordingPlayer((attemptId) =>
    setError({ attemptId, message: t('history.playError') }),
  )

  async function loadMore() {
    setLoading(true)
    setError(null)
    try {
      const next = await getAttempts(page + 1, PAGE_SIZE)
      // 그사이 새 기록이 생기면 앞 페이지의 기록이 다시 올 수 있어 겹친 것은 뺍니다.
      setAttempts((now) => [
        ...now,
        ...next.items.filter((item) => !now.some(({ attemptId }) => attemptId === item.attemptId)),
      ])
      setPage(next.page)
      setTotal(next.total)
    } catch (cause) {
      setError({ message: toMessage(getErrorCode(cause)) })
    }
    setLoading(false)
  }

  return (
    <>
      <h2 className={styles.heading}>{t('history.heading')}</h2>
      <p className={styles.description}>{t(feedbackReady ? 'history.feedbackDescription' : 'history.description')}</p>

      <ul className={styles.list}>
        {attempts.map((attempt) => {
          const { name, detail, result } = toText(attempt)
          const { attemptId } = attempt
          return (
            <li key={attemptId}>
              <div className={styles.text}>
                <time dateTime={attempt.createdAt}>{toDate(attempt.createdAt)}</time>
                {feedbackReady ? <Link to={getFeedbackPath(attemptId)}>{name}</Link> : <strong>{name}</strong>}
                <small>{detail}</small>
              </div>
              <div className={styles.side}>
                <span className={styles.result} data-done={attempt.status === 'completed'}>{result}</span>
                <span className={styles.actions}>
                  {attempt.canPlay && (
                    <PlayButton
                      name={name}
                      active={player?.attemptId === attemptId}
                      loading={player?.attemptId === attemptId && player.loading}
                      onPlay={() => {
                        setError(null)
                        void play(attemptId)
                      }}
                      onStop={stop}
                    />
                  )}
                  {feedbackReady && <Icon name="chevron" size={20} />}
                </span>
              </div>
              {error?.attemptId === attemptId && (
                <div className={styles.error}><Notice kind="alert">{error.message}</Notice></div>
              )}
            </li>
          )
        })}
      </ul>

      {error && !error.attemptId && <Notice kind="alert">{error.message}</Notice>}
      {page * PAGE_SIZE < total && (
        <Button className={styles.more} variant="secondary" loading={loading} onClick={() => void loadMore()}>
          {t('history.more')}
        </Button>
      )}
    </>
  )
}
