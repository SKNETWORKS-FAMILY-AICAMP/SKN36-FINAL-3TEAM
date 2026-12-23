import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate, useNavigate } from 'react-router'
import { useDocumentTitle } from '../../app/useRouteInfo'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import { LoadingView, MessageView } from '../../components/StatusView'
import {
  cancelGoogleSignup,
  completeGoogleSignup,
  getGoogleSignup,
  getSession,
  saveConsents,
} from '../../services/api/auth'
import { getErrorCode } from '../../services/api/client'
import { useSession } from '../../session/context'
import SessionPending from '../../session/SessionPending'
import { getHomePath } from '../../session/state'
import type { ConsentAgreement, MemberConsentKind } from '../../types/session'
import ConsentForm from './ConsentForm'
import styles from './TermsPage.module.css'

const signupConsents: MemberConsentKind[] = ['terms', 'privacy']

/** Google 가입, UP 첫 로그인, 재동의에 같이 씁니다. 확인 순서는 api.md 3장을 따릅니다. */
export default function TermsPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const { state, signIn, signOut } = useSession()
  const [signup, setSignup] = useState<'loading' | 'error' | 'pending' | 'none'>('loading')
  useDocumentTitle()

  const checkSignup = useCallback(
    () =>
      getGoogleSignup().then(
        ({ pending }) => setSignup(pending ? 'pending' : 'none'),
        () => setSignup('error'),
      ),
    [],
  )

  useEffect(() => {
    void checkSignup()
  }, [checkSignup])

  async function handleBack() {
    // 동의 전에는 로그인 화면만 갈 수 있습니다. 로그아웃하면 아래 Navigate가 이동시킵니다.
    if (signup !== 'pending') return signOut()
    // 가입을 그만두면 서버에 남은 가입 대기 상태도 지웁니다.
    await cancelGoogleSignup()
    await navigate('/login')
  }

  async function handleAgree(consents: ConsentAgreement[]) {
    if (signup !== 'pending') {
      await saveConsents(i18n.language, consents)
      signIn(await getSession())
      return
    }
    try {
      signIn(await completeGoogleSignup(i18n.language, consents))
      setSignup('none')
    } catch (error) {
      // 가입 대기 시간이 지났으면 Google 로그인부터 다시 합니다.
      if (getErrorCode(error) !== 'INVALID_STATE') throw error
      await navigate('/login', { replace: true })
    }
  }

  function renderContent() {
    if (signup === 'loading') return <LoadingView />
    if (signup === 'error') {
      return (
        <MessageView
          kind="error"
          title={t('status.connectionTitle')}
          description={t('status.connectionDescription')}
          action={
            <Button
              onClick={() => {
                setSignup('loading')
                void checkSignup()
              }}
            >
              {t('action.retry')}
            </Button>
          }
        />
      )
    }
    if (signup === 'pending') return <ConsentForm kinds={signupConsents} onAgree={handleAgree} />

    const home = getHomePath(state)
    if (!home) return <SessionPending />
    if (state.status !== 'member') return <Navigate to="/login" replace />
    if (home !== '/signup/terms') return <Navigate to={home} replace />
    return (
      <>
        <ConsentForm kinds={state.info.requiredConsents} onAgree={handleAgree} />
        <Link className={styles.leave} to="/settings/delete-account">{t('page.deleteAccount')}</Link>
      </>
    )
  }

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <button
          type="button"
          aria-label={t('action.back')}
          disabled={signup === 'loading'}
          onClick={() => void handleBack().catch(() => setSignup('error'))}
        >
          <Icon name="back" />
        </button>
        <span>{t('terms.header')}</span>
      </header>
      <main className={styles.main}>{renderContent()}</main>
    </div>
  )
}
