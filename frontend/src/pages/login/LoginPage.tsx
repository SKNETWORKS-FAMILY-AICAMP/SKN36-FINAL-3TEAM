import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import Button from '../../components/Button'
import Notice from '../../components/Notice'
import RingRingScene from '../../components/RingRingScene'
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

  const requiredError = (isMissing: boolean) => (isMissing ? t('error.required') : undefined)

  return (
    <div className={styles.page}>
      <div className={styles.hero}>
        <RingRingScene motion={errorCode ? 'loginError' : 'login'} size={170} />
        <h1>{t('login.welcome')}</h1>
      </div>
      <form className={styles.form} noValidate onSubmit={(event) => void handleSubmit(event)}>
        {state.status === 'guest' && state.notice === 'expired' && !errorCode && (
          <Notice>{t('start.expired')}</Notice>
        )}
        <TextField
          label={t('login.id')}
          name="username"
          placeholder={t('login.idPlaceholder')}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          invalid={errorCode === 'INVALID_CREDENTIALS'}
          error={requiredError(missing.username)}
        />
        <TextField
          label={t('login.password')}
          name="password"
          type="password"
          placeholder={t('login.passwordPlaceholder')}
          autoComplete="current-password"
          invalid={errorCode === 'INVALID_CREDENTIALS'}
          error={requiredError(missing.password)}
        />
        {errorCode && (
          <p className={styles.error} role="alert">
            {isGoogleError(errorCode) ? t(googleErrors[errorCode]) : toMessage(errorCode)}
          </p>
        )}
        <p className={styles.forgot}>{t('login.forgot')}</p>
        <Button type="submit" className={styles.submit} loading={submitting} disabled={openingGoogle}>
          {t('login.submit')}
        </Button>
      </form>

      <p className={styles.or}>{t('login.or')}</p>
      {/* TODO(LATER): WeChat, WhatsApp, LINE 연동을 시작하면 버튼 추가 */}
      <button
        type="button"
        className={styles.google}
        aria-label={t('login.google')}
        disabled={submitting || openingGoogle}
        aria-busy={openingGoogle || undefined}
        onClick={() => void handleGoogle()}
      >
        <GoogleIcon />
      </button>
    </div>
  )
}
