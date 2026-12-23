import { useCallback, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router'
import { useLoad, type Loaded } from '../../src/services/useLoad'
import { useAdmin } from '../session/context'

/** 관리자가 메뉴, 링크, 뒤로 가기를 눌러서 온 것이 아니라 새로고침이나 자동 이동으로 열린 화면인지 */
function useOpenedAutomatically() {
  const { firstLocation } = useAdmin()
  const location = useLocation()
  const type = useNavigationType()
  return location === firstLocation || type === 'REPLACE'
}

/** 화면에 필요한 값을 불러오면서, 관리자가 눌러서 보내는 요청인지 요청마다 알려 줍니다. */
export function useAdminLoad<T>(load: (automatic: boolean) => Promise<T>): Loaded<T> {
  const openedAutomatically = useOpenedAutomatically()
  const pressedReload = useRef(false)

  const result = useLoad(
    useCallback(() => {
      const automatic = openedAutomatically && !pressedReload.current
      pressedReload.current = false
      return load(automatic)
    }, [load, openedAutomatically]),
  )

  const { reload: loadAgain } = result
  const reload = useCallback(() => {
    pressedReload.current = true
    loadAgain()
  }, [loadAgain])
  return { ...result, reload }
}
