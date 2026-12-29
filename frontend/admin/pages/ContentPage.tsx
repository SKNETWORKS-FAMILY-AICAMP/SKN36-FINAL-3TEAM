import { useCallback, useRef, useState, type FormEvent } from 'react'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import Notice from '../../src/components/Notice'
import Pager from '../../src/components/Pager'
import { LoadingView, MessageView } from '../../src/components/StatusView'
import { getErrorCode } from '../../src/services/api/client'
import { getContents, saveContent, type AdminContent } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { getSaveErrorText } from '../text'
import SectionTabs from './SectionTabs'
import { useAdminLoad } from './useAdminLoad'
import { useEditor } from './useEditor'
import styles from './ContentForm.module.css'

const apparatusText = { mat: 'Mat', reformer: 'Reformer' }

const contentErrors: Record<string, string> = {
  CONTENT_ID_EXISTS: '이미 등록된 동작 ID예요. 목록에서 기존 동작을 선택해 수정해 주세요.',
  VALIDATION_ERROR: '필수값, 동작 ID, 교재 쪽수와 영상·자막 주소를 확인해 주세요.',
  NOT_FOUND: '이 동작을 찾을 수 없어요. 목록을 다시 불러와 주세요.',
}

export default function ContentPage() {
  useTitle('콘텐츠 관리')
  const [page, setPage] = useState(1)
  const load = useCallback((automatic: boolean) => getContents(page, automatic), [page])
  const list = useAdminLoad(load)
  const [saving, setSaving] = useState(false)
  const { editing, version, headingRef, show, select, markDirty, dialog } = useEditor<AdminContent>(saving)
  const pending = useRef(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  function clearMessages() {
    setError('')
    setStatus('')
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    const form = new FormData(event.currentTarget)
    const value = (name: string) => String(form.get(name) ?? '').trim()
    const pageStart = value('sourcePageStart')
    const pageEnd = value('sourcePageEnd')
    const content: AdminContent = {
      motionId: value('motionId'),
      name: value('name'),
      apparatus: value('apparatus') === 'reformer' ? 'reformer' : 'mat',
      textbookTitle: value('textbookTitle'),
      textbookEdition: value('textbookEdition'),
      sourcePageStart: pageStart ? Number(pageStart) : null,
      sourcePageEnd: pageEnd ? Number(pageEnd) : null,
      sourcePublished: form.has('sourcePublished'),
      cueing: value('cueing'),
      videoUrl: value('videoUrl'),
      captionsUrl: value('captionsUrl'),
      englishScript: value('englishScript'),
      videoPublished: form.has('videoPublished'),
      published: form.has('published'),
    }
    setStatus('')
    setError('')
    if (!content.motionId || !content.name) {
      setError(contentErrors.VALIDATION_ERROR)
      return
    }
    if (content.sourcePageStart !== null && content.sourcePageEnd !== null
      && content.sourcePageEnd < content.sourcePageStart) {
      setError('끝 쪽수는 시작 쪽수보다 작을 수 없어요.')
      return
    }
    if (content.sourcePublished
      && !(content.textbookTitle && content.textbookEdition && content.sourcePageStart && content.sourcePageEnd)) {
      setError('출처를 공개하려면 교재명, 판본, 시작 쪽수와 끝 쪽수를 입력해 주세요.')
      return
    }
    if (content.videoPublished && !content.videoUrl) {
      setError('영상을 공개하려면 영상 URL을 입력해 주세요.')
      return
    }
    pending.current = true
    setSaving(true)
    try {
      const saved = await saveContent(content, editing !== null)
      show(saved)
      setStatus('콘텐츠를 저장했어요.')
      list.reload()
    } catch (cause) {
      const code = getErrorCode(cause)
      // 서버에는 저장됐을 수 있어 목록을 다시 불러옵니다.
      if (code === 'NETWORK_ERROR') list.reload()
      setError(contentErrors[code] ?? getSaveErrorText(code))
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  return (
    <>
      <div className={styles.heading}>
        <h1>콘텐츠 관리</h1>
        <Button disabled={saving} onClick={() => select(null, clearMessages)}>새 콘텐츠</Button>
      </div>
      <SectionTabs section="contents" />
      {list.status === 'loading' && <LoadingView />}
      {list.status === 'error' && <LoadError code={list.code} onRetry={list.reload} />}
      {list.status === 'ready' && (
        <>
          {list.data.items.length === 0 && <MessageView kind="empty" title="등록된 콘텐츠가 없어요" />}
          <ul className={styles.list}>
            {list.data.items.map((content) => (
              <li key={content.motionId}>
                <button
                  type="button"
                  aria-current={editing?.motionId === content.motionId || undefined}
                  disabled={saving}
                  onClick={() => select(content, clearMessages)}
                >
                  <strong>{content.name}</strong>
                  <span>{content.motionId} · {apparatusText[content.apparatus]}</span>
                  <span className={styles.badge} data-on={content.published}>
                    {content.published ? '공개' : '비공개'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <Pager {...list.data} onMove={setPage} />
        </>
      )}
      <form key={version} className={styles.form} onChange={markDirty} onSubmit={submit}>
        <h2 ref={headingRef} tabIndex={-1}>{editing ? '콘텐츠 수정' : '콘텐츠 등록'}</h2>
        <fieldset disabled={saving}>
          <legend>동작 정보</legend>
          <label>동작 ID
            <input name="motionId" maxLength={64} required pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
              readOnly={editing !== null} defaultValue={editing?.motionId} />
          </label>
          <label>동작 이름
            <input name="name" maxLength={200} required defaultValue={editing?.name} />
          </label>
          <label>기구
            <select name="apparatus" defaultValue={editing?.apparatus ?? 'mat'}>
              {Object.entries(apparatusText).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </fieldset>
        <label className={styles.checkbox}>
          <input type="checkbox" name="published" disabled={saving} defaultChecked={editing?.published} />
          회원 목록과 검색에 공개
        </label>
        <fieldset disabled={saving}>
          <legend>교재·큐잉·영상</legend>
          <label>교재명
            <input name="textbookTitle" maxLength={200} defaultValue={editing?.textbookTitle} />
          </label>
          <label>교재 판본
            <input name="textbookEdition" maxLength={100} defaultValue={editing?.textbookEdition} />
          </label>
          <label>시작 쪽수
            <input type="number" name="sourcePageStart" min={1} max={Number.MAX_SAFE_INTEGER}
              defaultValue={editing?.sourcePageStart ?? ''} />
          </label>
          <label>끝 쪽수
            <input type="number" name="sourcePageEnd" min={1} max={Number.MAX_SAFE_INTEGER}
              defaultValue={editing?.sourcePageEnd ?? ''} />
          </label>
          <label className={styles.checkbox}>
            <input type="checkbox" name="sourcePublished" defaultChecked={editing?.sourcePublished} />
            공개 동작 상세에 교재 출처 표시
          </label>
          <label>큐잉 문구
            <textarea name="cueing" rows={4} maxLength={5000} defaultValue={editing?.cueing} />
          </label>
          <label>영상 URL
            <input type="url" name="videoUrl" maxLength={500} defaultValue={editing?.videoUrl} />
          </label>
          <label>영어 자막 URL (WebVTT)
            <input type="url" name="captionsUrl" maxLength={500} defaultValue={editing?.captionsUrl} />
          </label>
          <label>영어 스크립트
            <textarea name="englishScript" rows={4} maxLength={10000} defaultValue={editing?.englishScript} />
          </label>
          <label className={styles.checkbox}>
            <input type="checkbox" name="videoPublished" defaultChecked={editing?.videoPublished} />
            공개 동작에 영상·자막·스크립트 표시
          </label>
        </fieldset>
        <Button type="submit" disabled={saving || list.status !== 'ready'}>
          {saving ? '저장 중…' : '저장'}
        </Button>
      </form>
      {status && <p role="status">{status}</p>}
      {error && <Notice kind="alert">{error}</Notice>}
      {dialog}
    </>
  )
}
