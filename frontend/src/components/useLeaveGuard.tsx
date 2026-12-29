import { useCallback, useEffect, useState, type ReactNode } from 'react'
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
 * 로그인이 끝나서 화면이 바뀔 때는 묻지 않습니다. 이때 화면이 먼저 사라져 확인도 함께 없어집니다.
 */
export function useLeaveGuard(dirty: boolean): { ask: (action: Action) => void; dialog: ReactNode } {
  const { t } = useTranslation()
  const [action, setAction] = useState<Action | null>(null)
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname,
  )

  const ask = useCallback((next: Action) => (dirty ? setAction(() => next) : next()), [dirty])

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    guards.add(ask)
    window.addEventListener('beforeunload', warn)
    return () => {
      guards.delete(ask)
      window.removeEventListener('beforeunload', warn)
    }
  }, [dirty, ask])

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
      title={t('leave.title')}
      onClose={stay}
      actions={
        <>
          <Button variant="secondary" onClick={stay}>{t('leave.stay')}</Button>
          <Button onClick={leave}>{t('leave.leave')}</Button>
        </>
      }
    >
      {t('leave.description')}
    </Modal>
  )
  return { ask, dialog }
}
