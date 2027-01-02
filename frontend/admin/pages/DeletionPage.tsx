import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router'
import Button from '../../src/components/Button'
import Checkbox from '../../src/components/Checkbox'
import Modal from '../../src/components/Modal'
import Notice from '../../src/components/Notice'
import { ApiError, getErrorCode, useMock } from '../../src/services/api/client'
import { getDeletion, runDeletion } from '../adminApi'
import { useTitle } from '../layout/useTitle'
import {
  deletionStatusText,
  formatDateTime,
  getErrorText,
  getInvalidStateText,
  getMemberName,
  itemStatusText,
  itemText,
} from '../text'
import type { Deletion } from '../types'
import BackButton from './BackButton'
import DetailState from './DetailState'
import MemberLink from './MemberLink'
import styles from './Members.module.css'
import { useDetail } from './useDetail'

const POLL_INTERVAL = 3000

// TODO(PENDING): 삭제·보관 기준이 승인되면 실제 서버에서도 처리할 수 있게 변경. 그전에는 Mock에서만 처리
const canProcess = useMock

export default function DeletionPage() {
  const { requestId = '' } = useParams()
  const deletion = useDetail(useCallback((automatic: boolean) => getDeletion(requestId, automatic), [requestId]))
  useTitle('탈퇴 요청 상세')

  if (deletion.status !== 'ready') return <DetailState detail={deletion} listPath="/deletions" name="탈퇴 요청" />
  return <DeletionDetail key={requestId} first={deletion.data} />
}

function DeletionDetail({ first }: { first: Deletion }) {
  const [deletion, setDeletion] = useState(first)
  const [asking, setAsking] = useState(false)
  const [understood, setUnderstood] = useState(false)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const { requestId, status } = deletion
  // 버튼이 바뀌기 전에 두 번 눌러도 한 번만 요청합니다.
  const sending = useRef(false)

  // 늦게 온 예전 조회 결과가 새 상태를 덮어쓰지 않게 합니다.
  const lastRequest = useRef(0)
  const show = useCallback((next: Deletion) => {
    lastRequest.current += 1
    setRefreshFailed(false)
    setDeletion(next)
  }, [])
  const refresh = useCallback(
    async (automatic: boolean) => {
      lastRequest.current += 1
      const request = lastRequest.current
      try {
        const next = await getDeletion(requestId, automatic)
        if (request === lastRequest.current) show(next)
      } catch {
        if (request === lastRequest.current) setRefreshFailed(true)
      }
    },
    [requestId, show],
  )

  // 처리하는 동안 진행 상태를 다시 조회합니다. 실패하면 안내하고 다음 차례에 다시 조회합니다.
  const isProcessing = status === 'processing'
  useEffect(() => {
    if (!isProcessing) return
    const timer = setInterval(() => void refresh(true), POLL_INTERVAL)
    return () => clearInterval(timer)
  }, [isProcessing, refresh])

  async function handleRefresh() {
    setRefreshing(true)
    await refresh(false)
    setRefreshing(false)
  }

  function closeModal() {
    setAsking(false)
    setUnderstood(false)
  }

  async function run(action: 'start' | 'retry') {
    // 버튼이 막혀 있어도 승인 전에는 실제 서버에 삭제를 요청하지 않습니다.
    if (!canProcess || sending.current || (action === 'start' && !understood)) return
    sending.current = true
    setRunning(true)
    setError(null)
    try {
      show(await runDeletion(requestId, action))
    } catch (cause) {
      const code = getErrorCode(cause)
      if (code === 'INVALID_STATE' && cause instanceof ApiError) {
        // 보는 사이에 회원이 취소했거나 다른 관리자가 처리한 경우
        setError(getInvalidStateText(cause.details))
        await refresh(true)
      } else {
        setError(getErrorText(code))
      }
    }
    closeModal()
    setRunning(false)
    sending.current = false
  }

  const rows = [
    ['회원 번호', <MemberLink key="member" userId={deletion.userId} />],
    ['상태', deletionStatusText[status]],
    ['요청한 때', formatDateTime(deletion.requestedAt)],
    ['삭제를 시작할 수 있는 때', formatDateTime(deletion.scheduledAt)],
    ['삭제를 시작한 때', formatDateTime(deletion.startedAt)],
    ['내부 삭제를 마친 때', formatDateTime(deletion.completedAt)],
  ] as const

  return (
    <>
      <BackButton listPath="/deletions" />
      <h1 className={styles.name}>{getMemberName(deletion)}</h1>
      <dl className={`${styles.details} card`}>
        {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>

      {deletion.items.length > 0 && (
        <section className={styles.items}>
          <h2>항목별 처리 결과</h2>
          <ul className="card">
            {deletion.items.map(({ item, status: itemStatus, tryCount, processedAt }) => (
              <li key={item}>
                <strong>{itemText[item]}</strong>
                <span data-status={itemStatus}>{itemStatusText[itemStatus]}</span>
                <small>{tryCount}번 시도 · {formatDateTime(processedAt)}</small>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className={styles.actions}>
        <p role="status" className={styles.progress}>{isProcessing && !refreshFailed && '삭제하고 있어요. 결과는 자동으로 바뀌어요.'}</p>
        {status === 'received' && !deletion.isDue && (
          <Notice>요청하고 7일이 지나야 삭제를 시작할 수 있어요. 그전에는 회원이 취소할 수 있어요.</Notice>
        )}
        {status === 'completed' && (
          <Notice>우리 DB와 파일 저장소에서 지운 것만 뜻해요. 외부 업체와 백업에 남은 데이터는 따로 확인해야 해요.</Notice>
        )}
        {!canProcess && (deletion.isDue || status === 'partial_failed') && (
          <Notice>삭제·보관 기준이 승인되기 전에는 처리할 수 없어요.</Notice>
        )}
        {error && <Notice kind="alert">{error}</Notice>}
        {refreshFailed && (
          <>
            <Notice kind="alert">지금 상태를 확인하지 못했어요. 위의 내용이 최신이 아닐 수 있어요.</Notice>
            <Button variant="secondary" loading={refreshing} onClick={() => void handleRefresh()}>상태 다시 조회</Button>
          </>
        )}
        {deletion.isDue && (
          <Button variant="danger" disabled={!canProcess || !deletion.canStart} onClick={() => setAsking(true)}>삭제 시작</Button>
        )}
        {status === 'partial_failed' && (
          <Button disabled={!canProcess} loading={running} onClick={() => void run('retry')}>실패한 항목 다시 처리</Button>
        )}
      </div>

      <Modal
        open={asking}
        title="삭제를 시작할까요?"
        onClose={() => !running && closeModal()}
        actions={
          <>
            <Button variant="secondary" disabled={running} onClick={closeModal}>취소</Button>
            <Button variant="danger" disabled={!understood} loading={running} onClick={() => void run('start')}>
              삭제 시작
            </Button>
          </>
        }
      >
        <p>{getMemberName(deletion)}의 데이터를 삭제해요. 시작하면 멈추거나 되돌릴 수 없어요.</p>
        <Checkbox
          label="되돌릴 수 없다는 것을 확인했어요."
          checked={understood}
          onChange={(event) => setUnderstood(event.target.checked)}
        />
      </Modal>
    </>
  )
}
