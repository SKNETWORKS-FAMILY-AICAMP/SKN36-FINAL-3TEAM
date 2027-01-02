import { useLayoutEffect } from 'react'
import { useOutletContext } from 'react-router'

/** 화면이 자기를 감싼 MemberLayout에 부탁하는 일 */
export type LayoutActions = {
  setFocusMode: (isFocused: boolean) => void
  setHeaderTitle: (title: string) => void
}

/** 녹음과 분석 중처럼 한 가지만 해야 하는 단계에서 메뉴, 검색, 챗봇 버튼을 숨깁니다. MemberLayout 안의 화면에서 씁니다. */
export function useFocusMode() {
  const { setFocusMode } = useOutletContext<LayoutActions>()
  useLayoutEffect(() => {
    setFocusMode(true)
    return () => setFocusMode(false)
  }, [setFocusMode])
}

/** 상단의 뒤로 가기 옆에 동작 이름처럼 화면마다 다른 글을 보여 줍니다. */
export function useHeaderTitle(title: string) {
  const { setHeaderTitle } = useOutletContext<LayoutActions>()
  useLayoutEffect(() => {
    setHeaderTitle(title)
    return () => setHeaderTitle('')
  }, [title, setHeaderTitle])
}
