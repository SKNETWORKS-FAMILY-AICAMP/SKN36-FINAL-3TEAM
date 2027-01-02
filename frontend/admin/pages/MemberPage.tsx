import { useCallback } from 'react'
import { useParams } from 'react-router'
import { formatScore } from '../../src/components/format'
import { getMember } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { deletionStatusText, formatDateTime, getMemberName, memberTypeText } from '../text'
import BackButton from './BackButton'
import DetailState from './DetailState'
import styles from './Members.module.css'
import { useDetail } from './useDetail'

export default function MemberPage() {
  const { userId = '' } = useParams()
  const member = useDetail(useCallback((automatic: boolean) => getMember(userId, automatic), [userId]))
  useTitle('회원 상세')

  if (member.status !== 'ready') return <DetailState detail={member} listPath="/members" name="회원" />

  const data = member.data
  const rows = [
    ['회원 번호', data.userId],
    ['이메일', data.email ?? '—'],
    ['UP ID', data.upId ?? '—'],
    ['회원 유형', data.memberType ? memberTypeText[data.memberType] : '—'],
    ['가입일', formatDateTime(data.joinedAt)],
    ['녹음 횟수', `${data.attemptCount}회`],
    ['최고 점수', formatScore(data.highestScore)],
    ['최근 점수', formatScore(data.latestScore)],
    ['최근 5회 평균', formatScore(data.recentFiveAverage)],
    ['탈퇴 상태', data.deletionStatus ? deletionStatusText[data.deletionStatus] : '요청 없음'],
  ]
  return (
    <>
      <BackButton listPath="/members" />
      <h1 className={styles.name}>{getMemberName(data)}</h1>
      <dl className={`${styles.details} card`}>
        {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
    </>
  )
}
