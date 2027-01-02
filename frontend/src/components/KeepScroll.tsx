import { useLayoutEffect } from 'react'
import { ScrollRestoration, useLocation, useNavigationType } from 'react-router'

/** 방문 기록마다 마지막으로 보던 높이. 새로고침하면 비워집니다. */
const positions = new Map<string, number>()

const WAIT = 5000
const userActions = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/**
 * 뒤로 가기를 하면 보던 위치로 돌아갑니다.
 * ScrollRestoration은 화면이 바뀌는 순간에만 옮기는데, 그때는 목록을 불러오는 중이라 화면이 짧습니다.
 * 그래서 화면이 그 높이만큼 길어지면 한 번 더 옮깁니다. 그사이 회원이 직접 움직이면 그만둡니다.
 */
export default function KeepScroll() {
  const { key } = useLocation()
  const type = useNavigationType()

  useLayoutEffect(() => {
    const target = type === 'POP' ? (positions.get(key) ?? 0) : 0
    let restoring = target > 0
    const save = () => {
      if (!restoring) positions.set(key, window.scrollY)
    }
    const observer = new ResizeObserver(() => {
      const root = document.documentElement
      if (!restoring || root.scrollHeight - root.clientHeight < target) return
      window.scrollTo(0, target)
      stop()
    })
    function stop() {
      restoring = false
      observer.disconnect()
    }

    const timer = setTimeout(stop, WAIT)
    if (restoring) observer.observe(document.body)
    window.addEventListener('scroll', save, { passive: true })
    userActions.forEach((name) => window.addEventListener(name, stop, { passive: true }))
    return () => {
      clearTimeout(timer)
      stop()
      window.removeEventListener('scroll', save)
      userActions.forEach((name) => window.removeEventListener(name, stop))
    }
  }, [key, type])

  return <ScrollRestoration />
}
