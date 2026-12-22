import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Modal from '../../components/Modal'
import Notice from '../../components/Notice'
import { LoadingView, MessageView } from '../../components/StatusView'
import { useErrorMessage } from '../../components/useErrorMessage'
import { getCurrentConsents } from '../../services/api/auth'
import { getErrorCode } from '../../services/api/client'
import type { ConsentAgreement, ConsentDocument, MemberConsentKind } from '../../types/session'
import styles from './ConsentForm.module.css'

type ConsentFormProps = {
  /** 이번에 동의가 필요한 문서 */
  kinds: MemberConsentKind[]
  onAgree: (consents: ConsentAgreement[]) => Promise<void>
}

type MemberDocument = ConsentDocument & { kind: MemberConsentKind }

export default function ConsentForm({ kinds, onAgree }: ConsentFormProps) {
  const { t, i18n } = useTranslation()
  const toMessage = useErrorMessage()
  const [documents, setDocuments] = useState<MemberDocument[] | 'loading' | 'error'>('loading')
  const [read, setRead] = useState<MemberConsentKind[]>([])
  const [checked, setChecked] = useState<MemberConsentKind[]>([])
  const [openKind, setOpenKind] = useState<MemberConsentKind | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)

  const load = useCallback(
    () =>
      getCurrentConsents(i18n.language).then(
        ({ items }) =>
          setDocuments(items.filter((item): item is MemberDocument => item.kind !== 'recording_ai')),
        () => setDocuments('error'),
      ),
    [i18n.language],
  )

  useEffect(() => {
    void load()
  }, [load])

  function reload() {
    setDocuments('loading')
    setRead([])
    setChecked([])
    return load()
  }

  if (documents === 'loading') return <LoadingView />

  // 문서가 하나라도 없으면 동의를 받을 수 없습니다.
  const required = documents === 'error' ? [] : documents.filter(({ kind }) => kinds.includes(kind))
  if (required.length !== kinds.length) {
    return (
      <MessageView
        kind="error"
        title={t('page.error')}
        description={t('status.connectionDescription')}
        action={<Button onClick={() => void reload()}>{t('action.retry')}</Button>}
      />
    )
  }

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

  async function handleSubmit() {
    setSubmitting(true)
    setErrorCode(null)
    try {
      await onAgree(required.map(({ kind, version }) => ({ kind, version, agreed: true })))
    } catch (error) {
      const code = getErrorCode(error)
      setErrorCode(code)
      if (code === 'CONSENT_VERSION_CHANGED') await reload()
    }
    setSubmitting(false)
  }

  return (
    <div className={styles.form}>
      <h1>{t('page.terms')}</h1>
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
                <span>
                  <strong>{title}</strong>
                  <small>{t('terms.required')} · {t('terms.open')}</small>
                </span>
                <Icon name="chevron" size={22} />
              </button>
            </li>
          )
        })}
      </ul>

      <Notice>{t('terms.note')}</Notice>

      <div className={styles.bottom}>
        {errorCode && (
          <Notice kind="alert">
            {errorCode === 'CONSENT_VERSION_CHANGED' ? t('terms.changed') : toMessage(errorCode)}
          </Notice>
        )}
        <Button
          disabled={checked.length !== required.length}
          loading={submitting}
          onClick={() => void handleSubmit()}
        >
          {t('terms.submit')}
        </Button>
      </div>

      <Modal
        open={openDocument !== undefined}
        title={openKind ? t(`terms.${openKind}`) : ''}
        onClose={() => closeDocument(false)}
        actions={
          <>
            <Button variant="secondary" onClick={() => closeDocument(false)}>{t('action.close')}</Button>
            <Button onClick={() => closeDocument(true)}>{t('terms.agree')}</Button>
          </>
        }
      >
        {openDocument?.content}
      </Modal>
    </div>
  )
}
