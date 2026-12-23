import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Checkbox from '../../components/Checkbox'
import Icon from '../../components/Icon'
import LoadError from '../../components/LoadError'
import Modal from '../../components/Modal'
import Notice from '../../components/Notice'
import { LoadingView } from '../../components/StatusView'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getCurrentConsents, getSession, saveConsents } from '../../services/api/auth'
import { getErrorCode } from '../../services/api/client'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import type { ConsentDocument } from '../../types/session'
import styles from './RecordingConsent.module.css'

/** 첫 녹음 전, 문구가 바뀌었을 때, 철회한 뒤에 보여 줍니다. 동의하면 녹음 단계가 열립니다. */
export default function RecordingConsent() {
  const { i18n } = useTranslation()
  const [versionChanged, setVersionChanged] = useState(false)
  const load = useCallback(async () => {
    const { items } = await getCurrentConsents(i18n.language, 'recording_ai')
    const document = items.find(({ kind }) => kind === 'recording_ai')
    if (!document) throw new Error('recording_ai 동의 문구가 없습니다.')
    return document
  }, [i18n.language])
  const consent = useLoad(load)

  if (consent.status === 'loading') return <LoadingView />
  if (consent.status === 'error') return <LoadError code={consent.code} onRetry={consent.reload} />
  return (
    <ConsentCard
      document={consent.data}
      versionChanged={versionChanged}
      onVersionChanged={() => {
        setVersionChanged(true)
        consent.reload()
      }}
    />
  )
}

type ConsentCardProps = {
  document: ConsentDocument
  /** 읽는 사이에 문구가 바뀌어 다시 보여 주는 경우 */
  versionChanged: boolean
  onVersionChanged: () => void
}

function ConsentCard({ document, versionChanged, onVersionChanged }: ConsentCardProps) {
  const { t, i18n } = useTranslation()
  const toMessage = useErrorMessage()
  const { signIn } = useSession()
  const [open, setOpen] = useState(false)
  const [read, setRead] = useState(false)
  const [agreed, setAgreed] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  function closeDocument(agree: boolean) {
    setOpen(false)
    setRead(true)
    if (agree) setAgreed(true)
  }

  async function handleAgree() {
    setSubmitting(true)
    setErrorCode(null)
    try {
      const { kind, version } = document
      await saveConsents(i18n.language, [{ kind, version, agreed: true }])
      signIn(await getSession())
    } catch (error) {
      const code = getErrorCode(error)
      if (code === 'CONSENT_VERSION_CHANGED') onVersionChanged()
      else setErrorCode(code)
    }
    setSubmitting(false)
  }

  // TODO(PENDING): 요약 문구는 임시. 녹음·외부 AI 동의 문구가 승인되면 맞춰서 수정
  const summaries = [
    { title: t('record.recording'), description: t('record.recordingDescription') },
    { title: t('record.ai'), description: t('record.aiDescription') },
    { title: t('record.choices'), description: t('record.choicesDescription') },
  ]

  return (
    <div className={styles.consent}>
      <span className={styles.icon}><Icon name="mic" size={34} /></span>
      <h2>{t('record.consentTitle')}</h2>
      <p className={styles.description}>{t('record.consentDescription')}</p>

      <ul className={styles.summaries}>
        {summaries.map(({ title, description }) => (
          <li key={title}>
            <strong>{title}</strong>
            <p>{description}</p>
          </li>
        ))}
      </ul>

      <button type="button" className={styles.read} onClick={() => setOpen(true)}>
        {t('record.read')}
        <Icon name="chevron" size={20} />
      </button>
      <Checkbox
        label={t('record.agree')}
        checked={agreed}
        onChange={() => {
          // 아직 읽지 않았으면 안내문을 먼저 엽니다.
          if (read) setAgreed(!agreed)
          else setOpen(true)
        }}
      />
      <p className={styles.version}>{t('record.version', { version: document.version })}</p>

      {(errorCode || versionChanged) && (
        <Notice kind="alert">{errorCode ? toMessage(errorCode) : t('terms.changed')}</Notice>
      )}
      <Button className={styles.agree} disabled={!agreed} loading={submitting} onClick={() => void handleAgree()}>
        {t('record.agreeAction')}
      </Button>

      <Modal
        open={open}
        title={t('page.recordingConsent')}
        onClose={() => closeDocument(false)}
        actions={
          <>
            <Button variant="secondary" onClick={() => closeDocument(false)}>{t('action.close')}</Button>
            <Button onClick={() => closeDocument(true)}>{t('terms.agree')}</Button>
          </>
        }
      >
        {document.content}
      </Modal>
    </div>
  )
}
