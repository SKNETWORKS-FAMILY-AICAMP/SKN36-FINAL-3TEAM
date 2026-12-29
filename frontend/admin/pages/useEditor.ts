import { useEffect, useRef, useState } from 'react'
import { useLeaveGuard } from '../../src/components/useLeaveGuard'

/**
 * 목록에서 하나를 골라 고치는 화면(콘텐츠, FAQ)이 같이 씁니다.
 * 고친 내용이 있거나 저장하는 중이면 다른 항목을 고르거나 화면을 나가기 전에 묻습니다.
 */
export function useEditor<T>(saving: boolean) {
  const [editing, setEditing] = useState<T | null>(null)
  // 입력칸을 새 값으로 다시 만듭니다.
  const [version, setVersion] = useState(0)
  const [dirty, setDirty] = useState(false)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const moveToForm = useRef(false)
  const { ask, dialog } = useLeaveGuard(dirty, saving)

  function show(item: T | null) {
    setEditing(item)
    setVersion((now) => now + 1)
    setDirty(false)
  }

  /** 목록이나 새로 만들기 버튼으로 고를 때. 입력 영역의 제목으로 옮깁니다. */
  function select(item: T | null, onSelect: () => void) {
    ask(() => {
      moveToForm.current = true
      show(item)
      onSelect()
    })
  }

  useEffect(() => {
    if (!moveToForm.current) return
    moveToForm.current = false
    headingRef.current?.focus({ preventScroll: true })
    headingRef.current?.scrollIntoView({ block: 'start' })
  }, [version])

  return { editing, version, headingRef, show, select, markDirty: () => setDirty(true), dialog }
}
