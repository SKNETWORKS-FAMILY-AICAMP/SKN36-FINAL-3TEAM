import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import Pager from '../../components/Pager'
import { LoadingView, MessageView } from '../../components/StatusView'
import { formatDateTime } from '../../components/format'
import { useErrorMessage } from '../../components/useErrorMessage'
import { useLeaveGuard } from '../../components/useLeaveGuard'
import { getErrorCode } from '../../services/api/client'
import { getInquiries, sendInquiry } from '../../services/api/support'
import { useLoad } from '../../services/useLoad'
import type { InquiryList as InquiryListData } from '../../types/support'
import styles from './InquiriesPage.module.css'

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
  const load = useCallback(() => getInquiries(page), [page])
  const inquiries = useLoad(load)
  const leaveGuard = useLeaveGuard(body.trim() !== '', sending)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = body.trim()
    if (!message || sendingRef.current) return
    sendingRef.current = true
    setSending(true)
    setErrorCode(null)
    setSent(false)
    try {
      await sendInquiry(message)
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

function InquiryList({ page, data, onMove }: { page: number; data: InquiryListData; onMove: (page: number) => void }) {
  const { t, i18n } = useTranslation()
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
      <Pager {...data} page={page} onMove={onMove} />
    </>
  )
}
