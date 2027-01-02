import Icon from '../../components/Icon'
import ScoreRing from '../../components/ScoreRing'
import type { AttemptSummary } from '../../types/practice'
import styles from './AttemptBadge.module.css'

/** 기록 앞의 동그라미. 끝난 연습은 점수, 나머지는 상태 그림 */
export default function AttemptBadge({ status, overallScore }: AttemptSummary) {
  if (status === 'completed') return <ScoreRing score={overallScore} />
  return (
    <span className={styles.icon} data-failed={status === 'failed'}>
      <Icon name={status === 'failed' ? 'close' : 'mic'} size={20} />
    </span>
  )
}
