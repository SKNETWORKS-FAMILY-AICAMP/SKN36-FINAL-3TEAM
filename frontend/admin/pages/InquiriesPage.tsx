import { useCallback } from 'react'
import { Link, useSearchParams } from 'react-router'
import LoadError from '../../src/components/LoadError'
import Pager from '../../src/components/Pager'
import { LoadingView } from '../../src/components/StatusView'
import { getInquiries } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { formatDateTime } from '../text'
import EmptyPage from './EmptyPage'
import styles from './InquiriesPage.module.css'
import cards from './Members.module.css'
import { readPage } from './readPage'
import { useAdminLoad } from './useAdminLoad'

export default function InquiriesPage() {
  useTitle('문의 관리')
  const [params, setParams] = useSearchParams()
  const page = readPage(params)
  const load = useCallback((automatic: boolean) => getInquiries(page, automatic), [page])
  const inquiries = useAdminLoad(load)
  const move = (next: number) => setParams({ page: String(next) })

  return (
    <>
      <h1 className={styles.title}>문의 관리</h1>
      {inquiries.status === 'loading' && <LoadingView />}
      {inquiries.status === 'error' && <LoadError code={inquiries.code} onRetry={inquiries.reload} />}
      {inquiries.status === 'ready' && (
        <>
          {inquiries.data.items.length === 0 && (
            <EmptyPage total={inquiries.data.total} title="표시할 문의가 없어요" onFirst={() => move(1)} />
          )}
          <ul className={`${cards.cards} card`} hidden={inquiries.data.items.length === 0}>
            {inquiries.data.items.map((inquiry) => (
              <li key={inquiry.id}>
                <Link to={`/inquiries/${inquiry.id}`}>문의 #{inquiry.id}</Link>
                <p className={cards.badge} data-alert={!inquiry.answer}>
                  {inquiry.answer ? '답변 완료' : '답변 대기'}
                </p>
                <p className={styles.preview}>{inquiry.body}</p>
                <p>회원 번호 {inquiry.userId} · <time dateTime={inquiry.createdAt}>{formatDateTime(inquiry.createdAt)}</time></p>
              </li>
            ))}
          </ul>
          <Pager {...inquiries.data} onMove={move} />
        </>
      )}
    </>
  )
}
