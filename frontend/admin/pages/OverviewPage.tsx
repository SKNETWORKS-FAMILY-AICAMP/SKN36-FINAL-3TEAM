import LoadError from '../../src/components/LoadError'
import { LoadingView } from '../../src/components/StatusView'
import { getOverview } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import styles from './OverviewPage.module.css'
import { useAdminLoad } from './useAdminLoad'

export default function OverviewPage() {
  useTitle('운영 현황')
  const overview = useAdminLoad(getOverview)

  function renderOverview() {
    if (overview.status === 'loading') return <LoadingView />
    if (overview.status === 'error') return <LoadError code={overview.code} onRetry={overview.reload} />
    const { date, enabledMembers, membersJoinedToday, practiceSubmissionsToday, unansweredInquiries } = overview.data
    const metrics = [
      ['활성 회원 계정', enabledMembers, '명'],
      ['오늘 신규 가입', membersJoinedToday, '명'],
      ['오늘 연습 제출', practiceSubmissionsToday, '건'],
      ['미답변 문의', unansweredInquiries, '건'],
    ] as const

    return (
      <>
        <p>시드니 기준 <time dateTime={date}>{date}</time></p>
        <dl className={styles.metrics}>
          {metrics.map(([label, value, unit]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value.toLocaleString('ko-KR')}{unit}</dd>
            </div>
          ))}
        </dl>
        <p>AI/API 사용량·비용은 집계 준비 중이에요.</p>
      </>
    )
  }

  return (
    <>
      <h1>운영 현황</h1>
      {renderOverview()}
    </>
  )
}
