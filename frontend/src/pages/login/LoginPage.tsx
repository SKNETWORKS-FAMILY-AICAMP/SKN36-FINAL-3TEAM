import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import Button from '../../components/Button'
import Notice from '../../components/Notice'
import TextField from '../../components/TextField'
import { useErrorMessage } from '../../components/useErrorMessage'
import { login, startGoogleLogin } from '../../services/api/auth'
import { getErrorCode } from '../../services/api/client'
import { useSession } from '../../session/context'
import GoogleIcon from './GoogleIcon'
import styles from './LoginPage.module.css'

/** 서버가 Google 로그인 뒤에 붙이는 ?error= 값과 안내 문구 */
const googleErrors = {
  google: 'login.googleError',
  google_unverified: 'login.googleUnverified',
  google_external: 'login.googleExternal',
} as const

function isGoogleError(value: string | null): value is keyof typeof googleErrors {
  return value !== null && Object.hasOwn(googleErrors, value)
}

export default function LoginPage() {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const { state, signIn } = useSession()
  const [searchParams] = useSearchParams()
  const [errorCode, setErrorCode] = useState<string | null>(() => {
    const error = searchParams.get('error')
    return isGoogleError(error) ? error : null
  })
  const [missing, setMissing] = useState({ username: false, password: false })
  const [submitting, setSubmitting] = useState(false)
  const [openingGoogle, setOpeningGoogle] = useState(false)

  // Google 화면에서 뒤로 가기로 돌아오면 버튼을 다시 누를 수 있게 합니다.
  useEffect(() => {
    const reset = () => setOpeningGoogle(false)
    window.addEventListener('pageshow', reset)
    return () => window.removeEventListener('pageshow', reset)
  }, [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const username = String(form.get('username'))
    const password = String(form.get('password'))

    setErrorCode(null)
    setMissing({ username: !username, password: !password })
    if (!username || !password) return

    setSubmitting(true)
    try {
      // 로그인하면 SessionGate가 회원 상태에 맞는 화면으로 보냅니다.
      signIn(await login(username, password))
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setSubmitting(false)
    }
  }

  async function handleGoogle() {
    setErrorCode(null)
    setOpeningGoogle(true)
    try {
      // 성공하면 Google 화면으로 이동하므로 버튼을 막아 둡니다.
      await startGoogleLogin()
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setOpeningGoogle(false)
    }
  }

  return (
    <div className={styles.login}>
      <p className={styles.brand}>{t('page.start')}</p>
      <h1>{t('page.login')}</h1>

      {state.status === 'guest' && state.notice === 'expired' && !errorCode && (
        <Notice>{t('start.expired')}</Notice>
      )}

      <form className={styles.form} noValidate onSubmit={(event) => void handleSubmit(event)}>
        <TextField
          label={t('login.id')}
          name="username"
          placeholder={t('login.idPlaceholder')}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          error={missing.username ? t('error.required') : undefined}
        />
        <TextField
          label={t('login.password')}
          name="password"
          type="password"
          placeholder={t('login.passwordPlaceholder')}
          autoComplete="current-password"
          error={missing.password ? t('error.required') : undefined}
        />
        <p className={styles.forgot}>{t('login.forgot')}</p>
        {errorCode && (
          <Notice kind="alert">
            {isGoogleError(errorCode) ? t(googleErrors[errorCode]) : toMessage(errorCode)}
          </Notice>
        )}
        <Button type="submit" loading={submitting} disabled={openingGoogle}>{t('login.submit')}</Button>
      </form>

      <p className={styles.divider}>{t('login.or')}</p>
      {/* TODO(LATER): WeChat, WhatsApp, LINE 연동을 시작하면 버튼 추가 */}
      <button
        type="button"
        className={styles.google}
        disabled={submitting || openingGoogle}
        aria-busy={openingGoogle || undefined}
        onClick={() => void handleGoogle()}
      >
        <GoogleIcon />
        {t('login.google')}
      </button>
    </div>
  )
}
