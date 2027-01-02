import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Checkbox from '../../components/Checkbox'
import ConsentDocumentModal from '../../components/ConsentDocumentModal'
import Icon from '../../components/Icon'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import PageTitle from '../../components/PageTitle'
import RingRingScene from '../../components/RingRingScene'
import { LoadingView } from '../../components/StatusView'
import { useConsentSubmit } from '../../components/useConsentSubmit'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getCurrentConsents, getSession, saveConsents } from '../../services/api/auth'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import type { ConsentDocument } from '../../types/session'
import styles from './RecordingConsent.module.css'

/** 첫 녹음 전, 문구가 바뀌었을 때, 철회한 뒤에 보여 줍니다. 동의하면 녹음 단계가 열립니다. */
export default function RecordingConsent({ onCancel }: { onCancel: () => void }) {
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
      onCancel={onCancel}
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
  onCancel: () => void
  onVersionChanged: () => void
}

function ConsentCard({ document, versionChanged, onCancel, onVersionChanged }: ConsentCardProps) {
  const { t, i18n } = useTranslation()
  const toMessage = useErrorMessage()
  const { signIn } = useSession()
  const [open, setOpen] = useState(false)
  const [read, setRead] = useState(false)
  const [agreed, setAgreed] = useState(false)
  const { submitting, errorCode, submit } = useConsentSubmit(async () => {
    const { kind, version } = document
    await saveConsents(i18n.language, [{ kind, version, agreed: true }])
    signIn(await getSession())
  }, onVersionChanged)

  function closeDocument(agree: boolean) {
    setOpen(false)
    setRead(true)
    if (agree) setAgreed(true)
  }

  // TODO(PENDING): 요약 문구는 임시. 녹음·외부 AI 동의 문구가 승인되면 맞춰서 수정
  const summaries = [
    { icon: 'mic', title: t('record.recording'), description: t('record.recordingDescription') },
    { icon: 'globe', title: t('record.ai'), description: t('record.aiDescription') },
  ] as const

  return (
    <div className={styles.consent}>
      <div className={styles.scene}><RingRingScene motion="still" size={160} /></div>
      <PageTitle>{t('record.consentTitle')}</PageTitle>
      <p>{t('record.consentDescription')}</p>

      <ul className={`${styles.summaries} card`}>
        {summaries.map(({ icon, title, description }) => (
          <li key={title}>
            <span className={styles.icon}><Icon name={icon} size={20} /></span>
            <div>
              <strong>{title}</strong>
              <p>{description}</p>
            </div>
          </li>
        ))}
      </ul>

      <button type="button" className={styles.read} onClick={() => setOpen(true)}>
        {t('record.read')}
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
      <p className={styles.note}>{t('record.choicesDescription')}</p>
      <Button disabled={!agreed} loading={submitting} onClick={() => void submit()}>
        {t('record.agreeAction')}
      </Button>
      <Button variant="secondary" disabled={submitting} onClick={onCancel}>{t('record.notNow')}</Button>

      <ConsentDocumentModal
        open={open}
        title={t('page.recordingConsent')}
        content={document.content}
        onClose={closeDocument}
      />
    </div>
  )
}
