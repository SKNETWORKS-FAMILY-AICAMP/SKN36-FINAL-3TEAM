import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import LoadError from '../../components/LoadError'
import { LoadingView } from '../../components/StatusView'
import { formatScore, getSydneyHour } from '../../components/format'
import { getMotions } from '../../services/api/content'
import { getAttempts, getDashboard } from '../../services/api/practice'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import ActivityGrid from './ActivityGrid'
import styles from './MyPage.module.css'
import RecentAttempts from './RecentAttempts'
import ResumeCard from './ResumeCard'

// TODO(INTEGRATION): 콘텐츠를 불러오지 못해도 회원 기록은 보이도록 오류를 나눠서 처리
async function loadMyPage() {
  const [dashboard, attempts, motions] = await Promise.all([getDashboard(), getAttempts(1, 3), getMotions()])
  return { dashboard, attempts: attempts.items, motions, hour: getSydneyHour(new Date()) }
}

function getGreetingKey(hour: number) {
  if (hour < 12) return 'my.morning'
  return hour < 18 ? 'my.afternoon' : 'my.evening'
}

export default function MyPage() {
  const { t } = useTranslation()
  const { state } = useSession()
  const page = useLoad(loadMyPage)
  const name = state.status === 'member' ? state.info.user?.displayName : undefined

  if (page.status === 'loading') return <LoadingView />
  if (page.status === 'error') return <LoadError preparing code={page.code} onRetry={page.reload} />

  const { dashboard, attempts, motions, hour } = page.data
  const scores = [
    { key: 'latest', label: t('my.latest'), value: dashboard.latestScore },
    { key: 'average', label: t('my.average'), value: dashboard.recentFiveAverage },
    { key: 'best', label: t('my.best'), value: dashboard.highestScore },
  ]

  return (
    <>
      <h1 className={styles.title}>{t('nav.my')}</h1>
      <div className={styles.greeting}>
        <p className={styles.hello}>{t(getGreetingKey(hour), { name })}</p>
        <p>{t('my.greetingDescription')}</p>
      </div>

      <div className={styles.columns}>
        <ResumeCard resume={dashboard.resume} motions={motions} />

        <section>
          <div className={styles.heading}>
            <h2>{t('my.score')}</h2>
            <span>{t('my.scoreNote')}</span>
          </div>
          <dl className={styles.scores}>
            {scores.map(({ key, label, value }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{formatScore(value)}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section>
          <div className={styles.heading}>
            <h2>{t('my.days')}</h2>
            <span>{t('my.weeks')} · {t('my.streak', { count: dashboard.streakDays })}</span>
          </div>
          <ActivityGrid activity={dashboard.activity} />
        </section>

        <section>
          <div className={styles.heading}>
            <h2>{t('my.history')}</h2>
            {attempts.length > 0 && <Link to="/my/history">{t('my.seeAll')} ›</Link>}
          </div>
          <RecentAttempts attempts={attempts} motions={motions} />
        </section>
      </div>
    </>
  )
}
