import { useCallback } from 'react'
import { Link, useSearchParams } from 'react-router'
import LoadError from '../../src/components/LoadError'
import Pager from '../../src/components/Pager'
import { LoadingView, MessageView } from '../../src/components/StatusView'
import { getInquiries } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { formatDateTime } from '../text'
import styles from './InquiriesPage.module.css'
import cards from './Members.module.css'
import { useAdminLoad } from './useAdminLoad'

export default function InquiriesPage() {
  useTitle('문의 관리')
  const [params, setParams] = useSearchParams()
  const requestedPage = Number(params.get('page'))
  const page = Number.isInteger(requestedPage) && requestedPage >= 1 && requestedPage <= 1_000_000
    ? requestedPage : 1
  const load = useCallback((automatic: boolean) => getInquiries(page, automatic), [page])
  const inquiries = useAdminLoad(load)

  return (
    <>
      <h1 className={styles.title}>문의 관리</h1>
      {inquiries.status === 'loading' && <LoadingView />}
      {inquiries.status === 'error' && <LoadError code={inquiries.code} onRetry={inquiries.reload} />}
      {inquiries.status === 'ready' && (
        <>
          {inquiries.data.items.length === 0 && <MessageView kind="empty" title="표시할 문의가 없어요" />}
          <ul className={cards.cards}>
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
          <Pager {...inquiries.data} onMove={(next) => setParams({ page: String(next) })} />
        </>
      )}
    </>
  )
}
