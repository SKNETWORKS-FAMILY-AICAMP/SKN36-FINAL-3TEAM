import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import ConsentDocumentModal from '../../components/ConsentDocumentModal'
import Icon from '../../components/Icon'
import LoadError from '../../components/LoadError'
import Notice from '../../components/Notice'
import { RingRingCard } from '../../components/RingRingScene'
import { LoadingView } from '../../components/StatusView'
import { useConsentSubmit } from '../../components/useConsentSubmit'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getCurrentConsents } from '../../services/api/auth'
import { useLoad } from '../../services/useLoad'
import type { ConsentAgreement, ConsentDocument, MemberConsentKind } from '../../types/session'
import styles from './ConsentForm.module.css'

type ConsentFormProps = {
  /** 이번에 동의가 필요한 문서 */
  kinds: MemberConsentKind[]
  onAgree: (consents: ConsentAgreement[]) => Promise<void>
}

type MemberDocument = ConsentDocument & { kind: MemberConsentKind }

/** 언어나 문서 버전이 바뀌면 새 문서를 불러오고, 읽기와 동의를 처음부터 다시 받습니다. */
export default function ConsentForm({ kinds, onAgree }: ConsentFormProps) {
  const { i18n } = useTranslation()
  const [versionChanged, setVersionChanged] = useState(false)
  const load = useCallback(async () => {
    const { items } = await getCurrentConsents(i18n.language)
    return items.filter((item): item is MemberDocument => item.kind !== 'recording_ai')
  }, [i18n.language])
  const documents = useLoad(load)

  if (documents.status === 'loading') return <LoadingView />
  if (documents.status === 'error') return <LoadError code={documents.code} onRetry={documents.reload} />

  // 문서가 하나라도 없으면 동의를 받을 수 없습니다.
  const required = documents.data.filter(({ kind }) => kinds.includes(kind))
  if (required.length !== kinds.length) return <LoadError code="SERVER_ERROR" onRetry={documents.reload} />
  return (
    <DocumentForm
      required={required}
      versionChanged={versionChanged}
      onAgree={onAgree}
      onVersionChanged={() => {
        setVersionChanged(true)
        documents.reload()
      }}
    />
  )
}

type DocumentFormProps = {
  required: MemberDocument[]
  /** 읽는 사이에 문서가 바뀌어 다시 보여 주는 경우 */
  versionChanged: boolean
  onAgree: ConsentFormProps['onAgree']
  onVersionChanged: () => void
}

function DocumentForm({ required, versionChanged, onAgree, onVersionChanged }: DocumentFormProps) {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const [read, setRead] = useState<MemberConsentKind[]>([])
  const [checked, setChecked] = useState<MemberConsentKind[]>([])
  const [openKind, setOpenKind] = useState<MemberConsentKind | null>(null)
  const { submitting, errorCode, submit } = useConsentSubmit(
    () => onAgree(required.map(({ kind, version }) => ({ kind, version, agreed: true }))),
    onVersionChanged,
  )

  const openDocument = required.find(({ kind }) => kind === openKind)

  function toggle(kind: MemberConsentKind) {
    // 아직 읽지 않은 문서는 먼저 엽니다.
    if (!read.includes(kind)) setOpenKind(kind)
    else setChecked((now) => (now.includes(kind) ? now.filter((item) => item !== kind) : [...now, kind]))
  }

  function closeDocument(agree: boolean) {
    if (!openKind) return
    setRead((now) => [...now, openKind])
    if (agree) setChecked((now) => [...now.filter((item) => item !== openKind), openKind])
    setOpenKind(null)
  }

  return (
    <div className={styles.form}>
      <RingRingCard motion="still" tone="soft" size={150}>
        <h1>{t('terms.header')}</h1>
      </RingRingCard>
      <p className={styles.description}>{t('terms.description')}</p>

      <ul className={styles.documents}>
        {required.map(({ kind }) => {
          const title = t(`terms.${kind}`)
          return (
            <li key={kind}>
              <label>
                <input
                  type="checkbox"
                  aria-label={`${title} (${t('terms.required')})`}
                  checked={checked.includes(kind)}
                  onChange={() => toggle(kind)}
                />
              </label>
              <button
                type="button"
                aria-label={t('terms.openLabel', { title })}
                onClick={() => setOpenKind(kind)}
              >
                <span className={styles.icon}><Icon name={kind === 'terms' ? 'document' : 'lock'} size={22} /></span>
                <span className={styles.title}>
                  <strong>{title}</strong>
                  <small>{t('terms.required')}</small>
                </span>
                <span className={styles.open}>{t('terms.open')}</span>
              </button>
            </li>
          )
        })}
      </ul>

      <div className={styles.bottom}>
        {(errorCode || versionChanged) && (
          <Notice kind="alert">{errorCode ? toMessage(errorCode) : t('terms.changed')}</Notice>
        )}
        <p className={styles.note}>{t('terms.note')}</p>
        <Button
          disabled={checked.length !== required.length}
          loading={submitting}
          onClick={() => void submit()}
        >
          {t('terms.submit')}
        </Button>
      </div>

      <ConsentDocumentModal
        open={openDocument !== undefined}
        title={openKind ? t(`terms.${openKind}`) : ''}
        content={openDocument?.content}
        onClose={closeDocument}
      />
    </div>
  )
}
