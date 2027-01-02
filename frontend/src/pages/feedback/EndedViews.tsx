import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import RingRingScene from '../../components/RingRingScene'
import { formatDateTime } from '../../components/format'
import { useErrorMessage } from '../../components/useErrorMessage'
import type { AttemptDetail } from '../../types/practice'
import PreviewNotice from '../record/PreviewNotice'
import styles from './Feedback.module.css'

type EndedProps = { attempt: AttemptDetail; onRecordAgain: () => void }

/** 녹음이 지워질 시각. 서버가 보낸 시각이 남아 있을 때만 보여 줍니다. */
function useExpiryText({ recordingExpiresAt }: AttemptDetail) {
  const { t, i18n } = useTranslation()
  const [openedAt] = useState(() => Date.now())
  if (!recordingExpiresAt || Date.parse(recordingExpiresAt) <= openedAt) return null
  return t('feedback.expires', { time: formatDateTime(recordingExpiresAt, i18n.language) })
}

/** 판정 보류: 잘 들리지 않아 점수 없이 끝났습니다. */
export function DeferredView({ attempt, onRecordAgain }: EndedProps) {
  const { t } = useTranslation()
  const expiry = useExpiryText(attempt)
  const tips = [
    { icon: 'mic', title: t('feedback.closer'), description: t('feedback.closerDescription') },
    { icon: 'sound', title: t('feedback.quiet'), description: t('feedback.quietDescription') },
  ] as const

  return (
    <div className={styles.status}>
      <PreviewNotice about="evaluation" />
      <div className={styles.scene}>
        <RingRingScene motion="unclear" size={190} bubble={t('feedback.unclearBubble')} pinkBubble />
        <h2>{t('feedback.unclear')}</h2>
      </div>
      {/* TODO(INTEGRATION): 응답에 전사문이 들어오면 듣지 못한 단어를 표시한 문장 추가 */}
      <ul className={`${styles.steps} card`}>
        {tips.map(({ icon, title, description }) => (
          <li key={title}>
            <span><Icon name={icon} size={20} /></span>
            <div><strong>{title}</strong><small>{description}</small></div>
          </li>
        ))}
      </ul>
      <p className={styles.hint}>{t('feedback.noScore')} {expiry}</p>
      <Button className={styles.wide} onClick={onRecordAgain}>{t('record.recordAgain')}</Button>
    </div>
  )
}

const blockedReasons = [
  'in_progress', 'account_deletion', 'consent_withdrawn', 'recording_expired', 'limit_reached', 'consent_outdated',
] as const

type FailedProps = EndedProps & { isRetrying: boolean; errorCode: string; onRetry: () => void }

/** 분석 실패. 다시 분석할 수 있는지와 이유는 서버가 보낸 값을 따릅니다. */
export function FailedView({ attempt, onRecordAgain, isRetrying, errorCode, onRetry }: FailedProps) {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const expiry = useExpiryText(attempt)
  const reason = blockedReasons.find((item) => item === attempt.retryBlockedReason)

  return (
    <div className={styles.status}>
      <PreviewNotice about="evaluation" />
      <div className={styles.scene}>
        <RingRingScene motion="failed" size={210} />
        <h2>{t('history.failed')}</h2>
        <p className={styles.hint}>{t('feedback.noScoreSaved')} {attempt.canRetry && t('feedback.canRetry')} {expiry}</p>
      </div>
      {errorCode && !isRetrying && <Notice kind="alert">{toMessage(errorCode)}</Notice>}
      <Button
        className={styles.wide}
        disabled={!attempt.canRetry}
        loading={isRetrying}
        aria-describedby={attempt.canRetry ? undefined : 'retry-blocked'}
        onClick={onRetry}
      >
        {t('feedback.analyzeAgain')}
      </Button>
      {!attempt.canRetry && (
        <p id="retry-blocked" className={styles.hint}>{t(reason ? `feedback.${reason}` : 'feedback.cannotRetry')}</p>
      )}
      <Button className={styles.wide} variant="secondary" onClick={onRecordAgain}>{t('record.recordAgain')}</Button>
    </div>
  )
}
