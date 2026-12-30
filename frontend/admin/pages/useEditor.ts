import { useEffect, useRef, useState } from 'react'
import { useLeaveGuard } from '../../src/components/useLeaveGuard'
import { getErrorCode } from '../../src/services/api/client'
import { getErrorText, isUnconfirmed, unconfirmedText } from '../text'

/**
 * 목록에서 하나를 골라 고치는 화면(콘텐츠, FAQ)이 같이 씁니다.
 * 고친 내용이 있거나 저장하는 중이면 다른 항목을 고르거나 화면을 나가기 전에 묻습니다.
 * reload는 저장한 뒤 목록을 다시 불러오고, errorText는 화면마다 다른 오류 문구입니다.
 */
export function useEditor<T>(reload: () => void, errorText: Record<string, string>) {
  const [editing, setEditing] = useState<T | null>(null)
  // 입력칸을 새 값으로 다시 만듭니다.
  const [version, setVersion] = useState(0)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  // 버튼이 바뀌기 전에 두 번 눌러도 한 번만 저장합니다.
  const pending = useRef(false)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const moveToForm = useRef(false)
  const { ask, dialog } = useLeaveGuard(dirty, saving)

  function show(item: T | null) {
    setEditing(item)
    setVersion((now) => now + 1)
    setDirty(false)
  }

  /** problem은 보내기 전에 찾은 입력 오류. 있으면 보내지 않습니다. */
  async function save(problem: string | null, send: () => Promise<T>, doneText: string) {
    if (pending.current) return
    setStatus('')
    setError(problem ?? '')
    if (problem) return
    pending.current = true
    setSaving(true)
    try {
      show(await send())
      setStatus(doneText)
      reload()
    } catch (cause) {
      const code = getErrorCode(cause)
      const unconfirmed = isUnconfirmed(cause)
      // 서버에는 저장됐을 수 있어 목록을 다시 불러옵니다.
      if (unconfirmed) reload()
      setError(unconfirmed ? unconfirmedText : (errorText[code] ?? getErrorText(code)))
    } finally {
      pending.current = false
      setSaving(false)
    }
  }

  /** 목록이나 새로 만들기 버튼으로 고를 때. 입력 영역의 제목으로 옮깁니다. */
  function select(item: T | null) {
    ask(() => {
      moveToForm.current = true
      show(item)
      setStatus('')
      setError('')
    })
  }

  useEffect(() => {
    if (!moveToForm.current) return
    moveToForm.current = false
    headingRef.current?.focus({ preventScroll: true })
    headingRef.current?.scrollIntoView({ block: 'start' })
  }, [version])

  return { editing, version, headingRef, saving, error, status, select, save, markDirty: () => setDirty(true), dialog }
}
