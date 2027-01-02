import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useBlocker } from 'react-router'
import Button from './Button'
import Modal from './Modal'

type Action = () => void

const guards = new Set<(action: Action) => void>()

/** 화면 이동이 아닌 동작(로그아웃)을 하기 전에 씁니다. 작성 중인 내용이 없으면 바로 실행합니다. */
export function askBeforeLeaving(action: Action) {
  const ask = [...guards].at(-1)
  if (ask) ask(action)
  else action()
}

/**
 * 작성 중인 내용이 있으면 화면을 나가기 전에 물어봅니다.
 * 메뉴와 뒤로 가기는 확인 창을, 새로고침과 탭 닫기는 브라우저의 확인 창을 씁니다.
 * 저장하는 동안(saving)에는 고친 내용이 없어도 묻고, 저장이 끝나면 확인 창을 닫아 결과를 보여 줍니다.
 * 녹음(recording)은 주소의 단계만 바뀌어도 사라지므로, 같은 화면 안의 이동도 묻습니다.
 * 로그인이 끝나서 화면이 바뀔 때는 묻지 않습니다. 이때 화면이 먼저 사라져 확인도 함께 없어집니다.
 */
export function useLeaveGuard(
  dirty: boolean,
  saving = false,
  content: 'writing' | 'recording' = 'writing',
): { ask: (action: Action) => void; dialog: ReactNode } {
  const { t } = useTranslation()
  const [action, setAction] = useState<Action | null>(null)
  const active = dirty || saving
  const isRecording = content === 'recording'
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) => active
      && (currentLocation.pathname !== nextLocation.pathname
        || (isRecording && currentLocation.search !== nextLocation.search)),
  )

  const ask = useCallback((next: Action) => (active ? setAction(() => next) : next()), [active])

  useEffect(() => {
    if (!active) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    guards.add(ask)
    window.addEventListener('beforeunload', warn)
    return () => {
      guards.delete(ask)
      window.removeEventListener('beforeunload', warn)
    }
  }, [active, ask])

  const wasSaving = useRef(false)
  useEffect(() => {
    if (wasSaving.current && !saving) {
      setAction(null)
      blocker.reset?.()
    }
    wasSaving.current = saving
  }, [saving, blocker])

  function stay() {
    setAction(null)
    blocker.reset?.()
  }

  function leave() {
    setAction(null)
    if (blocker.state === 'blocked') blocker.proceed()
    else action?.()
  }

  const dialog = (
    <Modal
      open={blocker.state === 'blocked' || action !== null}
      title={t(saving ? 'leave.savingTitle' : isRecording ? 'leave.recordingTitle' : 'leave.title')}
      onClose={stay}
      actions={
        <>
          <Button variant="secondary" onClick={stay}>{t(saving ? 'leave.wait' : isRecording ? 'leave.recordingStay' : 'leave.stay')}</Button>
          <Button onClick={leave}>{t('leave.leave')}</Button>
        </>
      }
    >
      {t(saving ? (isRecording ? 'leave.sendingDescription' : 'leave.savingDescription') : isRecording ? 'leave.recordingDescription' : 'leave.description')}
    </Modal>
  )
  return { ask, dialog }
}
