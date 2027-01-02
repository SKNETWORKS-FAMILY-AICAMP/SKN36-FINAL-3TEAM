import { Link } from 'react-router'
import styles from './Members.module.css'

/** 문의나 탈퇴 요청에서 그 회원의 상세로 갑니다. 돌아올 곳이 목록이 아니라고 함께 알립니다. */
export default function MemberLink({ userId }: { userId: string }) {
  return (
    <Link className={styles.memberLink} to={`/members/${encodeURIComponent(userId)}`} state={{ fromDetail: true }}>
      {userId}
    </Link>
  )
}
