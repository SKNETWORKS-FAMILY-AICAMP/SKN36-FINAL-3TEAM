import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import Button from '../../src/components/Button'
import Modal from '../../src/components/Modal'
import Notice from '../../src/components/Notice'
import { useLeaveGuard } from '../../src/components/useLeaveGuard'
import { getErrorCode } from '../../src/services/api/client'
import { getInquiry, replyToInquiry, type AdminInquiry } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { formatDateTime, getErrorText } from '../text'
import BackButton from './BackButton'
import DetailState from './DetailState'
import styles from './InquiriesPage.module.css'
import MemberLink from './MemberLink'
import { useDetail } from './useDetail'

export default function InquiryPage() {
  useTitle('문의 상세')
  const { inquiryId = '' } = useParams()
  const load = useCallback((automatic: boolean) => getInquiry(inquiryId, automatic), [inquiryId])
  const detail = useDetail(load)

  return (
    <>
      <BackButton listPath="/inquiries" />
      {/* 없는 문의이면 DetailState의 안내가 제목입니다. */}
      {detail.status !== 'notFound' && <h1 className={styles.title}>문의 상세</h1>}
      {detail.status === 'ready'
        ? <InquiryReply key={inquiryId} inquiry={detail.data} reload={detail.reload} />
        : <DetailState detail={detail} listPath="/inquiries" name="문의" />}
    </>
  )
}

function InquiryReply({ inquiry, reload }: { inquiry: AdminInquiry; reload: () => void }) {
  const [saved, setSaved] = useState(inquiry)
  const [draft, setDraft] = useState('')
  const [asking, setAsking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const inFlight = useRef(false)
  const leaveGuard = useLeaveGuard(!saved.answer && draft.trim() !== '', saving)

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft.trim()) setAsking(true)
  }

  async function send() {
    const answer = draft.trim()
    if (!answer || saved.answer || inFlight.current) return
    inFlight.current = true
    setSaving(true)
    setError('')
    try {
      setSaved(await replyToInquiry(inquiry.id, answer))
    } catch (cause) {
      const code = getErrorCode(cause)
      setError(code === 'INVALID_STATE' ? '이미 답변이 등록된 문의예요.'
        : code === 'NETWORK_ERROR' ? '등록됐는지 확인하지 못했어요. 다시 등록해도 답변은 한 번만 저장돼요.'
          : getErrorText(code))
    } finally {
      inFlight.current = false
      setAsking(false)
      setSaving(false)
    }
  }

  return (
    <div className={styles.detail}>
      <section className={`${styles.section} card`} aria-labelledby="inquiry-heading">
        <h2 id="inquiry-heading">문의 #{inquiry.id}</h2>
        <p className={styles.meta}>
          회원 번호 <MemberLink userId={inquiry.userId} /> · <time dateTime={inquiry.createdAt}>{formatDateTime(inquiry.createdAt)}</time>
        </p>
        <p className="user-text">{inquiry.body}</p>
      </section>
      <section className={`${styles.section} card`} aria-labelledby="reply-heading">
        <h2 id="reply-heading">{saved.answer ? '답변 완료' : '답변 등록'}</h2>
        {saved.answer ? (
          <>
            <p className={styles.meta}>{formatDateTime(saved.answeredAt)}</p>
            <p className="user-text">{saved.answer}</p>
          </>
        ) : (
          <form className={styles.reply} onSubmit={confirm}>
            <label htmlFor="admin-inquiry-answer">답변 내용</label>
            <textarea id="admin-inquiry-answer" value={draft} onChange={(event) => setDraft(event.target.value)}
              maxLength={2000} rows={5} disabled={saving} required />
            <div><Button type="submit" disabled={saving || !draft.trim()}>답변 등록</Button></div>
          </form>
        )}
        {error && (
          <div className={styles.reply}>
            <Notice kind="alert">{error}</Notice>
            <div><Button variant="secondary" onClick={() => leaveGuard.ask(reload)}>문의 다시 불러오기</Button></div>
          </div>
        )}
      </section>
      <Modal
        open={asking}
        title="이 답변을 등록할까요?"
        onClose={() => !saving && setAsking(false)}
        actions={
          <>
            <Button variant="secondary" disabled={saving} onClick={() => setAsking(false)}>더 고치기</Button>
            <Button loading={saving} onClick={() => void send()}>등록</Button>
          </>
        }
      >
        <p>등록하면 회원에게 바로 보이고, 고치거나 지울 수 없어요.</p>
        <p className={`${styles.confirm} user-text`}>{draft.trim()}</p>
      </Modal>
      {leaveGuard.dialog}
    </div>
  )
}
