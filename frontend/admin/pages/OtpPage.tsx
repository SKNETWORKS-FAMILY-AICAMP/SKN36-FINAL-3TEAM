import { useRef, useState, type FormEvent } from 'react'
import Brand from '../../src/components/Brand'
import Button from '../../src/components/Button'
import Notice from '../../src/components/Notice'
import TextField from '../../src/components/TextField'
import { getErrorCode } from '../../src/services/api/client'
import { confirmOtp } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { useAdmin } from '../session/context'
import { getErrorText } from '../text'
import styles from './LoginPage.module.css'

export default function OtpPage() {
  const { signIn, signOut } = useAdmin()
  const [fieldError, setFieldError] = useState<string>()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'submit' | 'back' | null>(null)
  // 버튼이 바뀌기 전에 두 번 제출해도 한 번만 요청합니다.
  const sending = useRef(false)
  useTitle('OTP 확인')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (sending.current) return
    const code = String(new FormData(event.currentTarget).get('code'))
    setError(null)
    setFieldError(undefined)
    if (!/^\d{6}$/.test(code)) return setFieldError('숫자 6자리를 입력해 주세요.')

    sending.current = true
    setBusy('submit')
    try {
      signIn(await confirmOtp(code))
    } catch (cause) {
      const errorCode = getErrorCode(cause)
      if (errorCode === 'INVALID_CREDENTIALS') setFieldError('코드가 맞지 않아요.')
      else setError(getErrorText(errorCode))
      setBusy(null)
      sending.current = false
    }
  }

  async function handleBack() {
    if (sending.current) return
    sending.current = true
    setBusy('back')
    setError(null)
    try {
      await signOut()
    } catch (cause) {
      setError(getErrorText(getErrorCode(cause)))
      setBusy(null)
      sending.current = false
    }
  }

  return (
    <main className={styles.login}>
      <div className={`${styles.box} card`}>
        <div className={styles.brand}><Brand /></div>
        <h1>OTP 확인</h1>
        <p className={styles.description}>OTP 앱에 나온 6자리 코드를 입력해 주세요.</p>

        <form className={styles.form} noValidate onSubmit={(event) => void handleSubmit(event)}>
          <TextField
            label="OTP 인증 코드"
            name="code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            error={fieldError}
          />
          {error && <Notice kind="alert">{error}</Notice>}
          <Button type="submit" loading={busy === 'submit'} disabled={busy !== null}>관리자 로그인</Button>
          <Button variant="secondary" loading={busy === 'back'} disabled={busy !== null} onClick={() => void handleBack()}>
            처음부터 다시
          </Button>
        </form>
        <p className={styles.note}>OTP를 잃어버렸으면 서버 담당에게 문의해 주세요.</p>
      </div>
    </main>
  )
}
