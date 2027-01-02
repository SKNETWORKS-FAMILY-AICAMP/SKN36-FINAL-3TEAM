import { Link } from 'react-router'
import Icon from '../../src/components/Icon'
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
    // 목록 API에 활성 회원과 미답변 필터가 없어, 전체 목록으로 간다고 적습니다.
    const metrics = [
      ['활성 회원 계정', enabledMembers, '명', { to: '/members', text: '전체 회원 보기' }],
      ['오늘 신규 가입', membersJoinedToday, '명', null],
      ['오늘 연습 제출', practiceSubmissionsToday, '건', null],
      ['미답변 문의', unansweredInquiries, '건', { to: '/inquiries', text: '전체 문의 보기' }],
    ] as const

    return (
      <>
        <p>시드니 기준 <time dateTime={date}>{date}</time></p>
        <dl className={styles.metrics}>
          {metrics.map(([label, value, unit, link]) => (
            <div key={label} className="card">
              <dt>{label}</dt>
              <dd>{value.toLocaleString('ko-KR')}{unit}</dd>
              {link && <dd className={styles.link}><Link to={link.to}>{link.text}<Icon name="chevron" size={18} /></Link></dd>}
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
