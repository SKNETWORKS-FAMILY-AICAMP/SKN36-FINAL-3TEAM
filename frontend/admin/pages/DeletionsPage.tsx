import { useCallback } from 'react'
import { Link, useSearchParams } from 'react-router'
import LoadError from '../../src/components/LoadError'
import Pager from '../../src/components/Pager'
import { LoadingView } from '../../src/components/StatusView'
import { getDeletions } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { deletionStatusText, formatDateTime, getMemberName } from '../text'
import type { DeletionStatus } from '../types'
import styles from './Members.module.css'
import EmptyPage from './EmptyPage'
import SectionTabs from './SectionTabs'
import { readPage } from './readPage'
import { useAdminLoad } from './useAdminLoad'

const statuses = Object.keys(deletionStatusText) as DeletionStatus[]

export default function DeletionsPage() {
  const [params, setParams] = useSearchParams()
  const status = statuses.find((item) => item === params.get('status')) ?? null
  const page = readPage(params)
  useTitle('탈퇴 요청')

  const load = useCallback((automatic: boolean) => getDeletions(status, page, automatic), [status, page])
  const deletions = useAdminLoad(load)

  function renderList() {
    if (deletions.status === 'loading') return <LoadingView />
    if (deletions.status === 'error') return <LoadError code={deletions.code} onRetry={deletions.reload} />
    const { items, total, pageSize } = deletions.data
    const move = (next: number) => setParams({ ...(status && { status }), page: String(next) })
    if (items.length === 0) return <EmptyPage total={total} title="탈퇴 요청이 없어요" onFirst={() => move(1)} />
    return (
      <>
        <p className={styles.total}>{total}건</p>
        <ul className={`${styles.cards} card`}>
          {items.map((deletion) => (
            <li key={deletion.requestId}>
              <Link to={`/deletions/${encodeURIComponent(deletion.requestId)}`}>{getMemberName(deletion)}</Link>
              <p className={styles.badge} data-alert={deletion.isDue || deletion.status === 'partial_failed'}>
                {deletionStatusText[deletion.status]}
                {deletion.isDue && ' · 처리할 요청'}
              </p>
              <p>요청 {formatDateTime(deletion.requestedAt)}</p>
            </li>
          ))}
        </ul>
        <Pager
          page={page}
          pageSize={pageSize}
          total={total}
          onMove={move}
        />
      </>
    )
  }

  return (
    <>
      <h1>탈퇴 요청</h1>
      <SectionTabs section="members" />
      <label className={styles.filter}>
        상태
        <select
          value={status ?? ''}
          onChange={({ target }) => setParams(target.value ? { status: target.value } : {})}
        >
          <option value="">전체</option>
          {statuses.map((item) => <option key={item} value={item}>{deletionStatusText[item]}</option>)}
        </select>
      </label>
      {renderList()}
    </>
  )
}
