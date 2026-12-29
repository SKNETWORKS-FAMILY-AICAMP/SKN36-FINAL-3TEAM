import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Icon from '../../components/Icon'
import type { Motion } from '../../types/content'
import type { AttemptSummary } from '../../types/practice'
import styles from './RecentAttempts.module.css'
import { useAttemptText } from './attemptText'
import { feedbackReady, getFeedbackPath } from './feedback'

export default function RecentAttempts({ attempts, motions }: { attempts: AttemptSummary[]; motions: Motion[] | null }) {
  const { t } = useTranslation()
  const toText = useAttemptText(motions)

  if (attempts.length === 0) return <p className={styles.empty}>{t('history.emptyDescription')}</p>

  return (
    <ul className={styles.list}>
      {attempts.map((attempt) => {
        const { name, detail, result } = toText(attempt)
        const content = (
          <>
            <span className={styles.icon}>
              <Icon name={feedbackReady && attempt.canPlay ? 'play' : 'document'} size={18} />
            </span>
            <span className={styles.text}>
              <strong>{name}</strong>
              <small>{detail}</small>
            </span>
            <span className={styles.result} data-done={attempt.status === 'completed'}>{result}</span>
            {feedbackReady && <Icon name="chevron" size={18} />}
          </>
        )
        return (
          <li key={attempt.attemptId}>
            {feedbackReady
              ? <Link to={getFeedbackPath(attempt.attemptId)}>{content}</Link>
              : <div>{content}</div>}
          </li>
        )
      })}
    </ul>
  )
}
