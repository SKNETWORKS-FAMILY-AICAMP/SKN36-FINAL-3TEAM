import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router'
import { useHeaderTitle } from '../../app/useFocusMode'
import Button from '../../components/Button'
import LoadError from '../../components/LoadError'
import PageTitle from '../../components/PageTitle'
import RingRingScene from '../../components/RingRingScene'
import { LoadingView, MessageView } from '../../components/StatusView'
import { useMotions } from '../my/useMotions'
import AnalyzingView from './AnalyzingView'
import { DeferredView, FailedView } from './EndedViews'
import { feedbackOpen } from './path'
import ResultView from './ResultView'
import { isWaiting, useAttempt } from './useAttempt'

/** 분석 중 → 완료, 판정 보류, 실패. 녹음을 보낸 뒤와 연습 기록에서 들어옵니다. */
export default function FeedbackPage() {
  const { attemptId = '' } = useParams()
  if (!feedbackOpen) return <FeedbackClosed />
  // 다른 기록으로 옮기면 처음부터 다시 불러옵니다.
  return <Feedback key={attemptId} attemptId={attemptId} />
}

/** 주소를 직접 열었을 때. 결과를 조회하지 않고 연습 기록으로 안내합니다. */
function FeedbackClosed() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  return (
    <div className="narrow">
      <MessageView
        kind="empty"
        heading="h1"
        picture={<RingRingScene motion="noResult" />}
        title={t('status.preparingTitle')}
        description={t('feedback.closed')}
        action={<Button onClick={() => void navigate('/my/history', { replace: true })}>{t('page.history')}</Button>}
      />
    </div>
  )
}

function Feedback({ attemptId }: { attemptId: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { attempt, errorCode, reload, retry, isRetrying, retryErrorCode } = useAttempt(attemptId)
  const motions = useMotions()
  const motion = motions.items?.find(({ motionId }) => motionId === attempt?.motionId)
  const name = motion?.name ?? (motions.items ? t('history.unknownMotion') : (attempt?.motionId ?? ''))
  const isCompleted = !errorCode && attempt?.status === 'completed'
  useHeaderTitle(isCompleted ? name : '')

  function renderContent() {
    if (errorCode === 'NOT_FOUND') {
      return (
        <MessageView
          kind="empty"
          picture={<RingRingScene motion="noResult" />}
          title={t('feedback.notFound')}
          description={t('feedback.notFoundDescription')}
          action={<Button onClick={() => void navigate('/my/history', { replace: true })}>{t('page.history')}</Button>}
        />
      )
    }
    if (errorCode) return <LoadError code={errorCode} onRetry={reload} picture={<RingRingScene motion="contentsError" />} />
    if (!attempt) return <LoadingView />
    if (isWaiting(attempt)) return <AnalyzingView />

    const props = {
      attempt,
      onRecordAgain: () =>
        void navigate(`/practice/record/${encodeURIComponent(attempt.motionId)}?level=${attempt.level}`),
    }
    if (attempt.status === 'completed') return <ResultView {...props} name={name} />
    if (attempt.status === 'deferred') return <DeferredView {...props} />
    return <FailedView {...props} isRetrying={isRetrying} errorCode={retryErrorCode} onRetry={() => void retry(attempt)} />
  }

  return (
    // 결과만 두 칸으로 넓게 보여 줍니다.
    <div className={isCompleted ? undefined : 'narrow'}>
      <PageTitle hidden>{t('page.feedback')}</PageTitle>
      {renderContent()}
    </div>
  )
}
