import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import { LoadingView, MessageView } from '../../components/StatusView'
import { formatDateTime } from '../../components/format'
import { useErrorMessage } from '../../components/useErrorMessage'
import { useLeaveGuard } from '../../components/useLeaveGuard'
import { getErrorCode, request } from '../../services/api/client'
import { useLoad } from '../../services/useLoad'
import styles from './InquiriesPage.module.css'

type Inquiry = { id: string; body: string; createdAt: string; answer: string | null }
type InquiryPage = { items: Inquiry[]; total: number; pageSize: number }

const MAX_LENGTH = 2000

export default function InquiriesPage() {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const [page, setPage] = useState(1)
  const [body, setBody] = useState('')
  const [sending, setSending] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const sendingRef = useRef(false)
  const load = useCallback(() => request<InquiryPage>('GET', `/me/inquiries?page=${page}`), [page])
  const inquiries = useLoad(load)
  const leaveGuard = useLeaveGuard(body.trim() !== '')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = body.trim()
    if (!message || sendingRef.current) return
    sendingRef.current = true
    setSending(true)
    setErrorCode(null)
    setSent(false)
    try {
      await request<Inquiry>('POST', '/me/inquiries', { body: message })
      setBody('')
      setSent(true)
      if (page === 1) inquiries.reload()
      else setPage(1)
    } catch (cause) {
      setErrorCode(getErrorCode(cause))
    } finally {
      sendingRef.current = false
      setSending(false)
    }
  }

  return (
    <div className={styles.page}>
      <PageTitle>{t('inquiry.title')}</PageTitle>
      <form className={styles.form} onSubmit={submit}>
        <label htmlFor="inquiry-body">{t('inquiry.body')}</label>
        <textarea
          id="inquiry-body"
          value={body}
          placeholder={t('inquiry.placeholder')}
          aria-describedby="inquiry-count"
          rows={5}
          maxLength={MAX_LENGTH}
          required
          disabled={sending}
          onChange={(event) => {
            setBody(event.target.value)
            setSent(false)
          }}
        />
        <p id="inquiry-count" className={styles.count}>
          {t('inquiry.count', { length: body.length, max: MAX_LENGTH })}
        </p>
        <Button type="submit" loading={sending} disabled={!body.trim()}>{t('inquiry.send')}</Button>
      </form>
      {errorCode && (
        <Notice kind="alert">
          {errorCode === 'VALIDATION_ERROR' ? t('inquiry.invalid') : toMessage(errorCode)}
        </Notice>
      )}
      <div role="status">{sent && <Notice>{t('inquiry.sent')}</Notice>}</div>

      <h2 className={styles.heading}>{t('inquiry.history')}</h2>
      {inquiries.status === 'loading' && <LoadingView />}
      {inquiries.status === 'error' && <LoadError code={inquiries.code} onRetry={inquiries.reload} />}
      {inquiries.status === 'ready' && <InquiryList page={page} data={inquiries.data} onMove={setPage} />}
      {leaveGuard.dialog}
    </div>
  )
}

function InquiryList({ page, data, onMove }: { page: number; data: InquiryPage; onMove: (page: number) => void }) {
  const { t, i18n } = useTranslation()
  const last = Math.max(1, Math.ceil(data.total / data.pageSize))

  if (data.total === 0) return <MessageView kind="empty" title={t('inquiry.empty')} />

  return (
    <>
      <ul className={styles.list}>
        {data.items.map(({ id, body, createdAt, answer }) => (
          <li key={id}>
            <div className={styles.meta}>
              <time dateTime={createdAt}>{formatDateTime(createdAt, i18n.resolvedLanguage)}</time>
              <span className={styles.status} data-answered={answer !== null}>
                {t(answer === null ? 'inquiry.pending' : 'inquiry.answered')}
              </span>
            </div>
            <p className={styles.body}>{body}</p>
            {answer !== null && (
              <div className={styles.answer}>
                <strong>{t('inquiry.answer')}</strong>
                <p className={styles.body}>{answer}</p>
              </div>
            )}
          </li>
        ))}
      </ul>
      {last > 1 && (
        <nav className={styles.pager} aria-label={t('inquiry.pages')}>
          <Button variant="secondary" disabled={page <= 1} onClick={() => onMove(page - 1)}>{t('inquiry.previous')}</Button>
          <span>{page} / {last}</span>
          <Button variant="secondary" disabled={page >= last} onClick={() => onMove(page + 1)}>{t('inquiry.next')}</Button>
        </nav>
      )}
    </>
  )
}
