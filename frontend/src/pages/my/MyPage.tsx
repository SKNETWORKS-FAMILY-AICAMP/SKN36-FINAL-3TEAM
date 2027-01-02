import { useTranslation } from 'react-i18next'
import LoadError from '../../components/LoadError'
import ScoreRing from '../../components/ScoreRing'
import { LoadingView } from '../../components/StatusView'
import { getSydneyHour } from '../../components/format'
import { getAttempts, getDashboard } from '../../services/api/practice'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import ActivityGrid from './ActivityGrid'
import styles from './MyPage.module.css'
import RecentAttempts from './RecentAttempts'
import ResumeCard from './ResumeCard'
import { useMotions } from './useMotions'

async function loadMyPage() {
  const [dashboard, attempts] = await Promise.all([getDashboard(), getAttempts(1, 2)])
  return { dashboard, attempts: attempts.items, hour: getSydneyHour(new Date()) }
}

function getGreetingKey(hour: number) {
  if (hour < 12) return 'my.morning'
  return hour < 18 ? 'my.afternoon' : 'my.evening'
}

export default function MyPage() {
  const { t } = useTranslation()
  const { state } = useSession()
  const page = useLoad(loadMyPage)
  const motions = useMotions()
  const name = state.status === 'member' ? state.info.user?.displayName : undefined

  if (page.status === 'loading') return <LoadingView />
  if (page.status === 'error') return <LoadError code={page.code} onRetry={page.reload} />

  const { dashboard, attempts, hour } = page.data
  const scores = [
    { key: 'latest', label: t('my.latest'), value: dashboard.latestScore },
    { key: 'average', label: t('my.average'), value: dashboard.recentFiveAverage },
    { key: 'best', label: t('my.best'), value: dashboard.highestScore },
  ]

  return (
    <div className={styles.columns}>
      <div className={styles.column}>
        <h1 className={styles.hello}>{t(getGreetingKey(hour), { name })}</h1>
        <ResumeCard resume={dashboard.resume} motions={motions} />

        <section>
          <h2>{t('my.score')}</h2>
          <dl className={`${styles.scores} card`}>
            {scores.map(({ key, label, value }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd><ScoreRing score={value} large /></dd>
              </div>
            ))}
          </dl>
        </section>
      </div>

      <div className={styles.column}>
        <section>
          <h2>{t('my.days')}</h2>
          <div className="card">
            <p className={styles.streak}>{t('my.weeks')}, {t('my.streak', { count: dashboard.streakDays })}</p>
            <ActivityGrid activity={dashboard.activity} />
          </div>
        </section>

        <section>
          <h2>{t('my.history')}</h2>
          <RecentAttempts attempts={attempts} motions={motions.items} />
        </section>
      </div>
      {/* TODO(PENDING): 시안의 "다음 동작" 추천. 추천 기준과 응답이 정해지면 추가 */}
    </div>
  )
}
