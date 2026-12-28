import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import { LoadingView, MessageView } from '../../components/StatusView'
import { formatDateTime } from '../../components/format'
import { getErrorCode, request } from '../../services/api/client'
import { useLoad } from '../../services/useLoad'

type Inquiry = { id: string; body: string; createdAt: string; answer: string | null }
type InquiryPage = { items: Inquiry[]; total: number; pageSize: number }

export default function InquiriesPage() {
  const { t, i18n } = useTranslation()
  const [page, setPage] = useState(1)
  const [body, setBody] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const sendingRef = useRef(false)
  const load = useCallback(() => request<InquiryPage>('GET', `/me/inquiries?page=${page}`), [page])
  const inquiries = useLoad(load)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = body.trim()
    if (!message || sendingRef.current) return
    sendingRef.current = true
    setSending(true)
    setError(null)
    setSent(false)
    try {
      await request<Inquiry>('POST', '/me/inquiries', { body: message })
      setBody('')
      setSent(true)
      if (page === 1) inquiries.reload()
      else setPage(1)
    } catch (cause) {
      setError(getErrorCode(cause))
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }

  return (
    <>
      <PageTitle>{t('inquiry.title')}</PageTitle>
      <form onSubmit={submit}>
        <label htmlFor="inquiry-body">{t('inquiry.body')}</label>
        <div>
          <textarea id="inquiry-body" value={body} onChange={(event) => setBody(event.target.value)}
            rows={5} maxLength={2000} required disabled={sending} />
        </div>
        <Button type="submit" loading={sending} disabled={!body.trim()}>{t('inquiry.send')}</Button>
      </form>
      {error && <Notice kind="alert">{t(error === 'VALIDATION_ERROR' ? 'inquiry.invalid' : 'error.SERVER_ERROR')}</Notice>}
      {sent && <div role="status"><Notice>{t('inquiry.sent')}</Notice></div>}
      <h2>{t('inquiry.history')}</h2>
      {inquiries.status === 'loading' && <LoadingView />}
      {inquiries.status === 'error' && <LoadError code={inquiries.code} onRetry={inquiries.reload} />}
      {inquiries.status === 'ready' && (
        <>
          {inquiries.data.items.length === 0
            ? <MessageView kind="empty" title={t('inquiry.empty')} />
            : <ul>{inquiries.data.items.map((inquiry) => (
                <li key={inquiry.id}>
                  <time dateTime={inquiry.createdAt}>
                    {formatDateTime(inquiry.createdAt, i18n.resolvedLanguage)}
                  </time>
                  <p style={{ whiteSpace: 'pre-wrap' }}>{inquiry.body}</p>
                  <p style={{ whiteSpace: 'pre-wrap' }}>{inquiry.answer ?? t('inquiry.pending')}</p>
                </li>
              ))}</ul>}
          {page > 1 && <Button onClick={() => setPage(page - 1)}>{t('inquiry.previous')}</Button>}
          {page * inquiries.data.pageSize < inquiries.data.total && (
            <Button onClick={() => setPage(page + 1)}>{t('inquiry.next')}</Button>
          )}
        </>
      )}
    </>
  )
}
