import { useCallback, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import Pager from '../../src/components/Pager'
import { LoadingView } from '../../src/components/StatusView'
import { formatScore } from '../../src/components/format'
import { getMembers, type MemberFilter } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { useAdmin } from '../session/context'
import { deletionStatusText, getMemberName, memberTypeText } from '../text'
import type { MemberType } from '../types'
import EmptyPage from './EmptyPage'
import styles from './Members.module.css'
import SectionTabs from './SectionTabs'
import { useAdminLoad } from './useAdminLoad'

/** 방문 기록에 남기는 검색 조건과, 검색한 관리자의 번호 */
type SavedFilter = MemberFilter & { adminId: string }

const noFilter: MemberFilter = { keyword: '', memberType: null, page: 1 }

export default function MembersPage() {
  const navigate = useNavigate()
  // 이메일과 UP ID가 주소와 서버 로그에 남지 않도록, 검색 조건은 주소 대신 방문 기록의 state에 둡니다.
  const saved = useLocation().state as SavedFilter | null
  const { state } = useAdmin()
  const adminId = state.status === 'admin' ? state.session.admin.id : ''
  // 다른 관리자가 검색한 조건은 뒤로 가기를 해도 쓰지 않습니다.
  const { keyword, memberType, page } = saved?.adminId === adminId ? saved : noFilter
  useTitle('회원 관리')

  const load = useCallback(
    (automatic: boolean) => getMembers({ keyword, memberType, page }, automatic),
    [keyword, memberType, page],
  )
  const members = useAdminLoad(load)

  function move(change: Partial<MemberFilter>) {
    void navigate('/members', { state: { adminId, keyword, memberType, page: 1, ...change } satisfies SavedFilter })
  }

  function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    move({ keyword: String(new FormData(event.currentTarget).get('keyword')).trim() })
  }

  function renderList() {
    if (members.status === 'loading') return <LoadingView />
    if (members.status === 'error') return <LoadError code={members.code} onRetry={members.reload} />
    const { items, total, pageSize } = members.data
    if (items.length === 0) return <EmptyPage total={total} title="조건에 맞는 회원이 없어요" onFirst={() => move({ page: 1 })} />
    return (
      <>
        <p className={styles.total}>{total}명</p>
        <ul className={`${styles.cards} card`}>
          {items.map((member) => (
            <li key={member.userId}>
              <Link to={`/members/${encodeURIComponent(member.userId)}`}>{getMemberName(member)}</Link>
              <p className={styles.badge}>
                {member.memberType && memberTypeText[member.memberType]}
                {member.deletionStatus && ` · 탈퇴 ${deletionStatusText[member.deletionStatus]}`}
              </p>
              <p>녹음 {member.attemptCount}회 · 최근 {formatScore(member.latestScore)}</p>
            </li>
          ))}
        </ul>
        <Pager page={page} pageSize={pageSize} total={total} onMove={(next) => move({ page: next })} />
      </>
    )
  }

  return (
    <>
      <h1>회원 관리</h1>
      <SectionTabs section="members" />
      {/* key를 바꿔서, 뒤로 가기를 해도 검색칸이 지금 검색어와 같게 합니다. */}
      <form key={keyword} className={styles.search} role="search" onSubmit={handleSearch}>
        <input
          type="search"
          name="keyword"
          defaultValue={keyword}
          autoComplete="off"
          aria-label="이메일이나 UP ID"
          placeholder="이메일이나 UP ID 검색"
        />
        <Button type="submit">검색</Button>
      </form>
      <label className={styles.filter}>
        회원 유형
        <select
          value={memberType ?? ''}
          onChange={(event) => move({ memberType: (event.target.value || null) as MemberType | null })}
        >
          <option value="">전체</option>
          <option value="student">수강생</option>
          <option value="general">일반</option>
        </select>
      </label>
      {renderList()}
    </>
  )
}
