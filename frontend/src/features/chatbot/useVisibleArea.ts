import { useEffect, type RefObject } from 'react'

/**
 * 휴대폰 키보드는 화면 크기를 바꾸지 않고 아래쪽을 덮습니다.
 * 키보드를 뺀 보이는 영역을 CSS 변수로 넣어, 입력칸과 닫기 버튼이 가려지지 않게 합니다.
 */
export function useVisibleArea(ref: RefObject<HTMLElement | null>, active: boolean) {
  useEffect(() => {
    const element = ref.current
    const viewport = window.visualViewport
    if (!active || !element || !viewport) return

    function update() {
      // 손가락으로 확대한 동안에는 보이는 영역이 아니라 원래 크기에 맞춥니다.
      if (!element || !viewport || viewport.scale > 1) return
      const covered = document.documentElement.clientHeight - viewport.height - viewport.offsetTop
      element.style.setProperty('--visible-top', `${viewport.offsetTop}px`)
      element.style.setProperty('--visible-height', `${viewport.height}px`)
      element.style.setProperty('--covered-bottom', `${Math.max(0, covered)}px`)
      // 주소창이 접히고 펴지는 정도의 변화는 키보드로 보지 않습니다.
      element.toggleAttribute('data-keyboard', document.documentElement.clientHeight - viewport.height > 120)
    }

    update()
    viewport.addEventListener('resize', update)
    viewport.addEventListener('scroll', update)
    return () => {
      viewport.removeEventListener('resize', update)
      viewport.removeEventListener('scroll', update)
    }
  }, [ref, active])
}
