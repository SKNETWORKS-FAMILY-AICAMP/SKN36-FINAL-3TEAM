import { useTranslation } from 'react-i18next'
import { useDateFormat } from '../../components/format'
import type { Dashboard } from '../../types/practice'
import styles from './ActivityGrid.module.css'

const MAX_LEVEL = 4

// TODO(PENDING): 받은 순서대로 7일씩 한 줄로 그림. 시작일과 주 경계가 확정되면 맞춰서 수정
export default function ActivityGrid({ activity }: { activity: Dashboard['activity'] }) {
  const { t } = useTranslation()
  const formatDay = useDateFormat()
  const times = activity.reduce((sum, { count }) => sum + count, 0)
  const days = activity.filter(({ count }) => count > 0).length

  return (
    <div className={styles.grid} role="img" aria-label={t('my.daysSummary', { times, days })}>
      {activity.map(({ date, count }) => (
        <span
          key={date}
          data-level={Math.min(count, MAX_LEVEL)}
          title={t('my.dayCount', { date: formatDay(`${date}T00:00:00Z`), count })}
        />
      ))}
    </div>
  )
}
