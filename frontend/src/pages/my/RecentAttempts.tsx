import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Icon from '../../components/Icon'
import type { Motion } from '../../types/content'
import type { AttemptSummary } from '../../types/practice'
import { feedbackOpen, getFeedbackPath } from '../feedback/path'
import AttemptBadge from './AttemptBadge'
import styles from './RecentAttempts.module.css'
import { useAttemptText } from './attemptText'

export default function RecentAttempts({ attempts, motions }: { attempts: AttemptSummary[]; motions: Motion[] | null }) {
  const { t } = useTranslation()
  const toText = useAttemptText(motions)

  if (attempts.length === 0) return <p className={`${styles.empty} card`}>{t('history.emptyDescription')}</p>

  return (
    <ul className={`${styles.list} card`}>
      {attempts.map((attempt) => {
        const { name, detail } = toText(attempt)
        const row = (
          <>
            <AttemptBadge {...attempt} />
            <span className={styles.text}>
              <strong>{name}</strong>
              <small>{detail}</small>
            </span>
          </>
        )
        return (
          <li key={attempt.attemptId}>
            {feedbackOpen ? (
              <Link className={styles.row} to={getFeedbackPath(attempt.attemptId)}>
                {row}
                <Icon name="chevron" size={18} />
              </Link>
            ) : (
              <div className={styles.row}>{row}</div>
            )}
          </li>
        )
      })}
      <li><Link className={styles.all} to="/my/history">{t('my.seeAll')}</Link></li>
    </ul>
  )
}
