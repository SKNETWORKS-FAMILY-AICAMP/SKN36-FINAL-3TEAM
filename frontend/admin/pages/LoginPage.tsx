import { useRef, useState, type FormEvent } from 'react'
import Brand from '../../src/components/Brand'
import Button from '../../src/components/Button'
import Notice from '../../src/components/Notice'
import TextField from '../../src/components/TextField'
import { getErrorCode } from '../../src/services/api/client'
import { login } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { useAdmin } from '../session/context'
import { getErrorText } from '../text'
import styles from './LoginPage.module.css'

const noticeText = {
  expired: '로그인이 끝났어요. 다시 로그인해 주세요.',
  forbidden: '관리자 권한이 없어요. 다시 로그인해 주세요.',
}

export default function LoginPage() {
  const { state, waitForOtp } = useAdmin()
  const [missing, setMissing] = useState({ email: false, password: false })
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  // 버튼이 바뀌기 전에 두 번 제출해도 한 번만 요청합니다.
  const sending = useRef(false)
  useTitle('로그인')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (sending.current) return
    const form = new FormData(event.currentTarget)
    const email = String(form.get('email')).trim()
    const password = String(form.get('password'))

    setError(null)
    setMissing({ email: !email, password: !password })
    if (!email || !password) return

    sending.current = true
    setSubmitting(true)
    try {
      await login(email, password)
      waitForOtp()
    } catch (cause) {
      const code = getErrorCode(cause)
      setError(code === 'INVALID_CREDENTIALS' ? '이메일이나 비밀번호가 맞지 않아요.' : getErrorText(code))
      setSubmitting(false)
      sending.current = false
    }
  }

  return (
    <main className={styles.login}>
      <div className={`${styles.box} card`}>
        <div className={styles.brand}><Brand /></div>
        <h1>관리자 로그인</h1>
        {state.status === 'guest' && state.notice && !error && <Notice>{noticeText[state.notice]}</Notice>}

        <form className={styles.form} noValidate onSubmit={(event) => void handleSubmit(event)}>
          <TextField
            label="이메일"
            name="email"
            type="email"
            autoComplete="username"
            error={missing.email ? '이메일을 입력해 주세요.' : undefined}
          />
          <TextField
            label="비밀번호"
            name="password"
            type="password"
            autoComplete="current-password"
            error={missing.password ? '비밀번호를 입력해 주세요.' : undefined}
          />
          {error && <Notice kind="alert">{error}</Notice>}
          <Button type="submit" loading={submitting}>다음</Button>
        </form>
        <p className={styles.note}>팀 전용 · 관리자 권한 확인 후 접속</p>
      </div>
    </main>
  )
}
