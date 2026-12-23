import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Modal from '../../components/Modal'
import Notice from '../../components/Notice'
import { useDateFormat } from '../../components/format'
import { getLoadErrorKey, useErrorMessage } from '../../components/useErrorMessage'
import { getMyConsents, withdrawRecordingConsent } from '../../services/api/account'
import { getErrorCode } from '../../services/api/client'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import type { ConsentStatus } from '../../types/session'
import styles from './SettingsPage.module.css'

function findRecordingConsent({ items }: { items: ConsentStatus[] }) {
  const consent = items.find(({ kind }) => kind === 'recording_ai')
  if (!consent) throw new Error('recording_ai 동의 상태가 없습니다.')
  return consent
}

async function loadConsent() {
  return findRecordingConsent(await getMyConsents())
}

function getStatusKey(consent: ConsentStatus) {
  if (consent.valid) return 'settings.valid'
  if (!consent.agreedAt) return 'settings.none'
  return consent.withdrawnAt ? 'settings.withdrawn' : 'settings.outdated'
}

/** 녹음·AI 처리 동의 상태와 철회 */
export default function RecordingConsentCard() {
  const { t } = useTranslation()
  const formatDate = useDateFormat()
  const toMessage = useErrorMessage()
  const { refresh, blockRecording } = useSession()
  const consent = useLoad(loadConsent)
  const [asking, setAsking] = useState(false)
  const [withdrawing, setWithdrawing] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  async function handleWithdraw() {
    setWithdrawing(true)
    setErrorCode(null)
    try {
      await withdrawRecordingConsent()
      blockRecording()
      setAsking(false)
      consent.reload()
      await refresh()
    } catch (error) {
      setErrorCode(getErrorCode(error))
    }
    setWithdrawing(false)
  }

  if (consent.status === 'loading') {
    return <div className={`${styles.card} ${styles.consent}`} role="status"><p>{t('status.loading')}</p></div>
  }
  if (consent.status === 'error') {
    return (
      <div className={`${styles.card} ${styles.consent}`}>
        <Notice kind="alert">{t(getLoadErrorKey(consent.code))}</Notice>
        <Button variant="secondary" onClick={consent.reload}>{t('action.retry')}</Button>
      </div>
    )
  }

  const { valid, agreedAt, agreedVersion, withdrawnAt } = consent.data
  return (
    <div className={`${styles.card} ${styles.consent}`}>
      <strong>{t(getStatusKey(consent.data))}</strong>
      {agreedAt && <p>{t('settings.agreedAt', { date: formatDate(agreedAt) })}</p>}
      {withdrawnAt && <p>{t('settings.withdrawnAt', { date: formatDate(withdrawnAt) })}</p>}
      {agreedVersion && <p>{t('settings.version', { version: agreedVersion })}</p>}
      {valid ? (
        <Button variant="secondary" onClick={() => setAsking(true)}>{t('settings.withdraw')}</Button>
      ) : (
        <p>{t('settings.askLater')}</p>
      )}

      {/* TODO(PENDING): 철회한 뒤 저장된 녹음·전사문·점수의 처리가 승인되면 안내 추가 */}
      <Modal
        open={asking}
        title={t('settings.withdrawTitle')}
        onClose={() => setAsking(false)}
        actions={
          <>
            <Button variant="secondary" disabled={withdrawing} onClick={() => setAsking(false)}>
              {t('action.cancel')}
            </Button>
            <Button loading={withdrawing} onClick={() => void handleWithdraw()}>{t('settings.withdraw')}</Button>
          </>
        }
      >
        {t('settings.withdrawDescription')}
        {errorCode && <Notice kind="alert">{toMessage(errorCode)}</Notice>}
      </Modal>
    </div>
  )
}
