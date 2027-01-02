import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import BackTextButton from '../components/BackTextButton'
import Button from '../components/Button'
import LoadError from '../components/LoadError'
import Notice from '../components/Notice'
import RingRingScene from '../components/RingRingScene'
import { LoadingView } from '../components/StatusView'
import { useDateFormat } from '../components/format'
import { useErrorMessage } from '../components/useErrorMessage'
import { changeLanguage } from '../i18n'
import { cancelDeletion, getDeletion } from '../services/api/account'
import { getErrorCode } from '../services/api/client'
import { useLoad } from '../services/useLoad'
import { useSession } from '../session/context'
import styles from './DeletionPendingPage.module.css'

async function loadDeletion() {
  const deletion = await getDeletion()
  return deletion && { ...deletion, isDue: Date.parse(deletion.scheduledAt) <= Date.now() }
}

/** 탈퇴를 요청한 회원이 다시 로그인하면 이 화면만 열립니다. */
export default function DeletionPendingPage() {
  const { t } = useTranslation()
  const formatDate = useDateFormat()
  const toMessage = useErrorMessage()
  const { signIn, signOut, refresh } = useSession()
  const deletion = useLoad(loadDeletion)
  const [busy, setBusy] = useState<'back' | 'cancel' | null>(null)
  const [started, setStarted] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  const language = deletion.status === 'ready' ? deletion.data?.language : undefined
  useEffect(() => {
    if (language) void changeLanguage(language)
  }, [language])

  async function run(kind: 'back' | 'cancel', action: () => Promise<void>) {
    setBusy(kind)
    setErrorCode(null)
    try {
      await action()
    } catch (error) {
      const code = getErrorCode(error)
      // 화면을 보는 사이에 삭제가 시작된 경우
      if (code === 'DELETION_ALREADY_STARTED') setStarted(true)
      else setErrorCode(code)
    }
    setBusy(null)
  }

  const data = deletion.status === 'ready' ? deletion.data : null
  const canCancel = data?.canCancel && !started

  function renderStatus() {
    if (deletion.status === 'loading') return <LoadingView />
    if (deletion.status === 'error') return <LoadError code={deletion.code} onRetry={deletion.reload} />
    // 다른 기기에서 이미 취소한 경우
    if (!data) return <Button onClick={() => void refresh()}>{t('action.reload')}</Button>
    if (!canCancel) return <p role="status">{t('deletion.started')}</p>
    return (
      <p>
        {data.isDue ? t('deletion.waiting') : t('deletion.from', { date: formatDate(data.scheduledAt) })}
        <br />
        {t('deletion.pending')}
      </p>
    )
  }

  return (
    <div className={styles.page}>
      <BackTextButton disabled={busy !== null} onClick={() => void run('back', signOut)}>
        {t('action.signOut')}
      </BackTextButton>
      <div className={styles.status}>
        <RingRingScene motion="deletionPending" size={180} />
        <h1>{t('page.deletionPending')}</h1>
        {renderStatus()}
      </div>
      {errorCode && <Notice kind="alert">{toMessage(errorCode)}</Notice>}
      {canCancel && (
        <Button
          loading={busy === 'cancel'}
          disabled={busy !== null}
          onClick={() => void run('cancel', async () => signIn(await cancelDeletion()))}
        >
          {t('deletion.cancel')}
        </Button>
      )}
    </div>
  )
}
