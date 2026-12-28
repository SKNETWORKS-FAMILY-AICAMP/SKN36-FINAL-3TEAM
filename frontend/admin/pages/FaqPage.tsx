import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import Notice from '../../src/components/Notice'
import { LoadingView } from '../../src/components/StatusView'
import { getErrorCode } from '../../src/services/api/client'
import { getFaqs, saveFaq, type AdminFaq, type FaqInput } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { getErrorText } from '../text'
import { useAdminLoad } from './useAdminLoad'
import styles from './ContentForm.module.css'

const languages = [['en', '영어'], ['ko', '한국어'], ['zh', '중국어']] as const

export default function FaqPage() {
  useTitle('FAQ 관리')
  const list = useAdminLoad(getFaqs)
  const [editing, setEditing] = useState<AdminFaq | null>(null)
  const [formVersion, setFormVersion] = useState(0)
  const [saving, setSaving] = useState(false)
  const saveInProgress = useRef(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  function select(faq: AdminFaq | null) {
    setEditing(faq)
    setFormVersion((version) => version + 1)
    setError('')
    setStatus('')
  }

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
      select(await saveFaq(faq, editing?.id ?? null))
      setStatus('FAQ를 저장했어요.')
      list.reload()
    } catch (cause) {
      const code = getErrorCode(cause)
      setError(code === 'VALIDATION_ERROR' ? '질문, 답변과 표시 순서를 확인해 주세요.' : getErrorText(code))
    } finally {
      saveInProgress.current = false
      setSaving(false)
    }
  }

  return (
    <>
      <div className={styles.heading}>
        <h1>FAQ 관리</h1>
        <Link to="/contents">콘텐츠 관리</Link>
        <button type="button" disabled={saving} onClick={() => select(null)}>새 FAQ</button>
      </div>
      {list.status === 'loading' && <LoadingView />}
      {list.status === 'error' && <LoadError code={list.code} onRetry={list.reload} />}
      {list.status === 'ready' && (
        list.data.items.length ? (
          <ul className={styles.list}>
            {list.data.items.map((faq) => (
              <li key={faq.id}>
                <button type="button" disabled={saving} onClick={() => select(faq)}>{faq.question_en}</button>
              </li>
            ))}
          </ul>
        ) : <p>등록된 FAQ가 없어요.</p>
      )}
      <form key={formVersion} className={styles.form} onSubmit={submit}>
        <h2>{editing ? 'FAQ 수정' : 'FAQ 등록'}</h2>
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
    </>
  )
}
