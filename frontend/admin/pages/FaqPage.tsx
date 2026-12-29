import { useRef, useState, type FormEvent } from 'react'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import Notice from '../../src/components/Notice'
import { LoadingView, MessageView } from '../../src/components/StatusView'
import { getErrorCode } from '../../src/services/api/client'
import { getFaqs, saveFaq, type AdminFaq, type FaqInput } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { getSaveErrorText } from '../text'
import SectionTabs from './SectionTabs'
import { useAdminLoad } from './useAdminLoad'
import { useEditor } from './useEditor'
import styles from './ContentForm.module.css'

const languages = [['en', '영어'], ['ko', '한국어'], ['zh', '중국어']] as const

export default function FaqPage() {
  useTitle('FAQ 관리')
  const list = useAdminLoad(getFaqs)
  const [saving, setSaving] = useState(false)
  const { editing, version, headingRef, show, select, markDirty, dialog } = useEditor<AdminFaq>(saving)
  const saveInProgress = useRef(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  function clearMessages() {
    setError('')
    setStatus('')
  }

  const missingLanguages = (faq: AdminFaq) =>
    languages.filter(([language]) => !faq[`question_${language}`] || !faq[`answer_${language}`])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saveInProgress.current) return
    const form = new FormData(event.currentTarget)
    const value = (name: string) => String(form.get(name) ?? '').trim()
    const faq: FaqInput = {
      question_en: value('question_en'), answer_en: value('answer_en'),
      question_ko: value('question_ko'), answer_ko: value('answer_ko'),
      question_zh: value('question_zh'), answer_zh: value('answer_zh'),
      sort_order: Number(value('sort_order')),
    }
    setStatus('')
    if (!faq.question_en || !faq.answer_en ||
        Boolean(faq.question_ko) !== Boolean(faq.answer_ko) ||
        Boolean(faq.question_zh) !== Boolean(faq.answer_zh)) {
      setError('영어 질문과 답변을 입력하고, 번역을 추가할 때도 질문과 답변을 함께 입력해 주세요.')
      return
    }

    saveInProgress.current = true
    setSaving(true)
    setError('')
    try {
      show(await saveFaq(faq, editing?.id ?? null))
      setStatus('FAQ를 저장했어요.')
      list.reload()
    } catch (cause) {
      const code = getErrorCode(cause)
      // 서버에는 저장됐을 수 있어 목록을 다시 불러옵니다.
      if (code === 'NETWORK_ERROR') list.reload()
      setError(code === 'VALIDATION_ERROR' ? '질문, 답변과 표시 순서를 확인해 주세요.' : getSaveErrorText(code))
    } finally {
      saveInProgress.current = false
      setSaving(false)
    }
  }

  return (
    <>
      <div className={styles.heading}>
        <h1>FAQ 관리</h1>
        <Button disabled={saving} onClick={() => select(null, clearMessages)}>새 FAQ</Button>
      </div>
      <SectionTabs section="contents" />
      {list.status === 'loading' && <LoadingView />}
      {list.status === 'error' && <LoadError code={list.code} onRetry={list.reload} />}
      {list.status === 'ready' && (
        list.data.items.length === 0 ? <MessageView kind="empty" title="등록된 FAQ가 없어요" /> : (
          <ul className={styles.list}>
            {list.data.items.map((faq) => (
              <li key={faq.id}>
                <button
                  type="button"
                  aria-current={editing?.id === faq.id || undefined}
                  disabled={saving}
                  onClick={() => select(faq, clearMessages)}
                >
                  <strong>{faq.question_en}</strong>
                  <span>표시 순서 {faq.sort_order}</span>
                  {missingLanguages(faq).map(([language, label]) => (
                    <span key={language} className={styles.badge} data-alert="true">{label} 번역 없음</span>
                  ))}
                </button>
              </li>
            ))}
          </ul>
        )
      )}
      <form key={version} className={styles.form} onChange={markDirty} onSubmit={submit}>
        <h2 ref={headingRef} tabIndex={-1}>{editing ? 'FAQ 수정' : 'FAQ 등록'}</h2>
        {languages.map(([language, label]) => (
          <fieldset key={language} disabled={saving}>
            <legend>{label}{language === 'en' ? ' (필수)' : ''}</legend>
            <label>{label} 질문
              <input name={`question_${language}`} required={language === 'en'} maxLength={300}
                defaultValue={editing?.[`question_${language}`]} />
            </label>
            <label>{label} 답변
              <textarea name={`answer_${language}`} required={language === 'en'} rows={3}
                defaultValue={editing?.[`answer_${language}`]} />
            </label>
          </fieldset>
        ))}
        <label>표시 순서
          <input type="number" name="sort_order" required min={-2147483648}
            max={2147483647} defaultValue={editing?.sort_order ?? 0} disabled={saving} />
        </label>
        <Button type="submit" disabled={saving}>{saving ? '저장 중…' : '저장'}</Button>
      </form>
      {status && <p role="status">{status}</p>}
      {error && <Notice kind="alert">{error}</Notice>}
      {dialog}
    </>
  )
}
