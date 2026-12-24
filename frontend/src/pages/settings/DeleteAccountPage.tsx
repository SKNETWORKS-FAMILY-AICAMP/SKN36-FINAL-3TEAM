import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import Checkbox from '../../components/Checkbox'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import TextField from '../../components/TextField'
import { useErrorMessage } from '../../components/useErrorMessage'
import { confirmIdentity, requestDeletion, sendDeletionCode } from '../../services/api/account'
import { getErrorCode } from '../../services/api/client'
import { useSession } from '../../session/context'
import styles from './DeleteAccountPage.module.css'

const RESEND_SECONDS = 60

/** 탈퇴 요청. UP 회원은 비밀번호, Google 회원은 이메일로 받은 코드로 본인을 확인합니다. */
export default function DeleteAccountPage() {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const navigate = useNavigate()
  const { state, endAfterDeletionRequest } = useSession()
  const isGoogle = state.status === 'member' && state.info.user?.loginMethod === 'google'

  const [understood, setUnderstood] = useState(false)
  const [sentTo, setSentTo] = useState<string | null>(null)
  const [resendIn, setResendIn] = useState(0)
  const [sending, setSending] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [fieldError, setFieldError] = useState<string>()
  const [error, setError] = useState<string | null>(null)
  // 본인 확인은 됐는데 탈퇴 요청만 실패하면, 다시 누를 때 한 번 쓴 코드를 또 보내지 않습니다.
  const verifiedUntil = useRef(0)

  useEffect(() => {
    if (resendIn === 0) return
    const timer = setTimeout(() => setResendIn(resendIn - 1), 1000)
    return () => clearTimeout(timer)
  }, [resendIn])

  async function handleSendCode() {
    setSending(true)
    setError(null)
    setFieldError(undefined)
    try {
      const { maskedEmail } = await sendDeletionCode()
      setSentTo(maskedEmail)
      setResendIn(RESEND_SECONDS)
    } catch (cause) {
      const code = getErrorCode(cause)
      if (code === 'INVALID_STATE') {
        // 이메일을 더 확인할 수 없게 된 회원입니다. 전에 보낸 코드도 쓸 수 없어 입력칸을 닫습니다.
        setSentTo(null)
        setResendIn(0)
        verifiedUntil.current = 0
      }
      setError(code === 'INVALID_STATE' ? t('deletion.noEmail') : toMessage(code))
    }
    setSending(false)
  }

  // 버튼이 막혀 있어도 제출될 수 있으므로 handleSubmit에서도 확인합니다.
  const canSubmit = understood && (!isGoogle || sentTo !== null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSubmit || submitting) return
    const value = String(new FormData(event.currentTarget).get('proof') ?? '')
    const isVerified = Date.now() < verifiedUntil.current

    setError(null)
    setFieldError(undefined)
    if (!isVerified && !value) return setFieldError(t('error.required'))
    if (!isVerified && isGoogle && !/^\d{6}$/.test(value)) return setFieldError(t('deletion.codeFormat'))

    setSubmitting(true)
    try {
      if (!isVerified) {
        const { expiresAt } = await confirmIdentity(isGoogle ? { code: value } : { password: value })
        verifiedUntil.current = Date.parse(expiresAt)
      }
      await requestDeletion()
      // 서버가 모든 기기를 로그아웃합니다. SessionGate가 시작 화면으로 보냅니다.
      endAfterDeletionRequest()
    } catch (cause) {
      const code = getErrorCode(cause)
      if (code === 'INVALID_CREDENTIALS') {
        setFieldError(t(isGoogle ? 'deletion.wrongCode' : 'deletion.wrongPassword'))
      } else if (code === 'REAUTH_REQUIRED') {
        verifiedUntil.current = 0
        setError(t('deletion.reauth'))
      } else {
        setError(code === 'RATE_LIMITED' && isGoogle ? t('deletion.tooMany') : toMessage(code))
      }
      setSubmitting(false)
    }
  }

  // TODO(PENDING): 삭제 항목과 안내 문구는 임시. 삭제·보관 기준이 승인되면 맞춰서 수정
  const affected = [t('deletion.account'), t('deletion.recordings'), t('deletion.feedback')]

  return (
    <form className={styles.page} noValidate onSubmit={(event) => void handleSubmit(event)}>
      <PageTitle>{t('page.deleteAccount')}</PageTitle>
      <h2>{t('deletion.heading')}</h2>
      <p className={styles.policy}>{t('deletion.policy')}</p>
      <ul className={styles.affected}>
        {affected.map((name) => (
          <li key={name}><Icon name="document" size={20} />{name}</li>
        ))}
      </ul>
      <Notice>{t('deletion.schedule')}</Notice>
      <Checkbox
        label={t('deletion.understand')}
        checked={understood}
        onChange={(event) => setUnderstood(event.target.checked)}
      />

      <h3>{t('deletion.identity')}</h3>
      {isGoogle && (
        <>
          {sentTo && (
            <>
              <p role="status">{t('deletion.codeSent', { email: sentTo })}</p>
              <p className={styles.policy}>{t('deletion.cannotOpen')}</p>
            </>
          )}
          <Button
            variant="secondary"
            loading={sending}
            disabled={resendIn > 0 || submitting}
            onClick={() => void handleSendCode()}
          >
            {!sentTo && t('deletion.sendCode')}
            {sentTo && (resendIn > 0 ? t('deletion.resendIn', { seconds: resendIn }) : t('deletion.resend'))}
          </Button>
        </>
      )}
      {isGoogle && sentTo && (
        <TextField
          label={t('deletion.code')}
          name="proof"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          error={fieldError}
        />
      )}
      {!isGoogle && (
        <TextField
          label={t('login.password')}
          name="proof"
          type="password"
          autoComplete="current-password"
          error={fieldError}
        />
      )}

      {error && <Notice kind="alert">{error}</Notice>}
      <div className={styles.actions}>
        <Button variant="secondary" disabled={submitting} onClick={() => void navigate('/settings', { replace: true })}>
          {t('action.cancel')}
        </Button>
        <Button type="submit" variant="danger" disabled={!canSubmit} loading={submitting}>
          {t('deletion.request')}
        </Button>
      </div>
    </form>
  )
}
