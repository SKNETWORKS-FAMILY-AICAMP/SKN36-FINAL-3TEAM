import { useCallback, useRef, useState, type FormEvent } from 'react'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import Notice from '../../src/components/Notice'
import Pager from '../../src/components/Pager'
import { LoadingView, MessageView } from '../../src/components/StatusView'
import { ApiError, getErrorCode } from '../../src/services/api/client'
import { createContent, getContents, updateContent, type AdminContent } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import { isUnconfirmed } from '../text'
import SectionTabs from './SectionTabs'
import { useAdminLoad } from './useAdminLoad'
import { useEditor } from './useEditor'
import styles from './ContentForm.module.css'

const apparatusText = { mat: 'Mat', reformer: 'Reformer' }

const contentErrors: Record<string, string> = {
  CONTENT_ID_EXISTS: '이미 등록된 동작 ID예요. 목록에서 기존 동작을 선택해 수정해 주세요.',
  VALIDATION_ERROR: '필수값, 동작 ID, 교재 쪽수와 영상·자막 주소를 확인해 주세요.',
  NOT_FOUND: '이 동작을 찾을 수 없어요. 목록을 다시 불러와 주세요.',
  CONTENT_UNREAD: '최신 내용을 불러오지 못해 저장하지 않았어요. 목록을 확인한 뒤 다시 저장해 주세요.',
  CONTENT_CHANGED: '그 사이에 다른 곳에서 바뀐 항목이 있어요. 목록에서 다시 골라 확인해 주세요.',
}

/** 보내기 전에 확인할 수 있는 입력 오류 */
function findProblem(content: AdminContent) {
  const { sourcePageStart: start, sourcePageEnd: end } = content
  if (!content.motionId || !content.name) return contentErrors.VALIDATION_ERROR
  if (start !== null && end !== null && end < start) return '끝 쪽수는 시작 쪽수보다 작을 수 없어요.'
  if (content.sourcePublished && !(content.textbookTitle && content.textbookEdition && start && end)) {
    return '출처를 공개하려면 교재명, 판본, 시작 쪽수와 끝 쪽수를 입력해 주세요.'
  }
  if (content.videoPublished && !content.videoUrl) return '영상을 공개하려면 영상 URL을 입력해 주세요.'
  return null
}

// 입력칸은 줄바꿈을 \n으로 바꾸고 앞뒤 공백을 지우므로 저장된 값도 똑같이 맞춰 비교합니다.
// 값이 없는 항목(null)은 화면에서 빈 칸이 되므로 빈 문자열과 같게 봅니다.
const normalize = (value: unknown) => (typeof value === 'string' ? value.replace(/\r\n?/g, '\n').trim() : value ?? '')
const same = (first: unknown, second: unknown) => normalize(first) === normalize(second)

/** 보냈지만 저장됐는지 모르는 값. 여러 번 보냈으면 모두 남깁니다. */
type Tried = Partial<Record<keyof AdminContent, unknown[]>>

/**
 * 보낼 항목을 고릅니다. 저장된 값(saved)과 다른 항목만 보내, 다른 화면에서 고친 항목을 예전 값으로 덮어쓰지 않습니다.
 * current는 저장됐는지 모르는 요청 뒤에 서버에서 다시 읽은 값입니다. 있으면 보낼 항목마다 비교합니다.
 * conflicted는 그 사이에 다른 곳에서 바뀌어, 보내면 덮어쓰게 되는 항목이 있는지입니다.
 */
function getChanges(content: AdminContent, saved: AdminContent, tried: Tried = {}, current?: AdminContent) {
  const changes: [string, unknown][] = []
  let conflicted = false
  for (const key of Object.keys(content) as (keyof AdminContent)[]) {
    const sent = tried[key] ?? []
    if (!sent.length && same(content[key], saved[key])) continue
    if (current) {
      if (same(current[key], content[key])) continue // 이미 원하는 값입니다.
      if (!same(current[key], saved[key]) && !sent.some((value) => same(current[key], value))) {
        conflicted = true
        continue
      }
    }
    changes.push([key, content[key]])
  }
  return { changes: Object.fromEntries(changes) as Partial<AdminContent>, conflicted }
}

/** 서버의 지금 값. 한 건 조회 API가 없어, 보던 쪽에 없으면 다른 쪽에서 찾습니다. */
async function readContent(motionId: string, page: number) {
  const match = (item: AdminContent) => item.motionId === motionId
  const first = await getContents(page, false)
  let found = first.items.find(match)
  for (let next = 1; !found && (next - 1) * first.pageSize < first.total; next += 1) {
    if (next !== page) found = (await getContents(next, false)).items.find(match)
  }
  return found
}

export default function ContentPage() {
  useTitle('콘텐츠 관리')
  const [page, setPage] = useState(1)
  const load = useCallback((automatic: boolean) => getContents(page, automatic), [page])
  const list = useAdminLoad(load)
  const { editing, version, headingRef, saving, error, status, select, save, markDirty, dialog } =
    useEditor<AdminContent>(list.reload, contentErrors)

  // 저장됐는지 모르는 값. 같은 항목을 다시 저장할 때만 씁니다.
  const unsure = useRef<{ saved: AdminContent | null; sent: Tried }>({ saved: null, sent: {} })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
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
    const tried = unsure.current.saved === editing ? unsure.current.sent : {}
    const retrying = Object.keys(tried).length > 0
    const first = editing && !retrying ? getChanges(content, editing) : null
    const nothing = first !== null && Object.keys(first.changes).length === 0
    const problem = findProblem(content) ?? (nothing ? '바뀐 내용이 없어요.' : null)

    async function send() {
      if (!editing) return createContent(content)
      let changes = first?.changes
      if (!changes) {
        // 저장됐는지 모르는 채로 다시 저장할 때는 서버의 지금 값을 읽고 비교합니다.
        // 읽지 못하면 무엇을 덮어쓰게 될지 몰라 보내지 않습니다.
        const current = await readContent(content.motionId, page).catch((cause: unknown) => {
          if (getErrorCode(cause) === 'AUTH_REQUIRED') throw cause
          throw new ApiError('CONTENT_UNREAD', 503)
        })
        if (!current) throw new ApiError('CONTENT_UNREAD', 503)
        const picked = getChanges(content, editing, tried, current)
        if (picked.conflicted) {
          list.reload()
          throw new ApiError('CONTENT_CHANGED', 409)
        }
        // 이미 반영돼 있으면 다시 보내지 않고 서버의 값을 보여 줍니다.
        if (Object.keys(picked.changes).length === 0) return current
        changes = picked.changes
      }
      try {
        return await updateContent(content.motionId, changes)
      } catch (cause) {
        if (isUnconfirmed(cause)) {
          const sent: Tried = { ...tried }
          for (const [key, value] of Object.entries(changes) as [keyof AdminContent, unknown][]) {
            sent[key] = [...(sent[key] ?? []), value]
          }
          unsure.current = { saved: editing, sent }
        }
        throw cause
      }
    }

    void save(problem, send, '콘텐츠를 저장했어요.')
  }

  return (
    <>
      <div className={styles.heading}>
        <h1>콘텐츠 관리</h1>
        <Button disabled={saving} onClick={() => select(null)}>새 콘텐츠</Button>
      </div>
      <SectionTabs section="contents" />
      <div className={styles.split}>
        <div>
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
                      className="card"
                      aria-current={editing?.motionId === content.motionId || undefined}
                      disabled={saving}
                      onClick={() => select(content)}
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
        </div>
        <div>
          <form key={version} className={styles.form} onChange={markDirty} onSubmit={submit}>
            <h2 ref={headingRef} tabIndex={-1}>{editing ? '콘텐츠 수정' : '콘텐츠 등록'}</h2>
            <fieldset className="card" disabled={saving}>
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
            <fieldset className="card" disabled={saving}>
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
        </div>
      </div>
      {dialog}
    </>
  )
}
