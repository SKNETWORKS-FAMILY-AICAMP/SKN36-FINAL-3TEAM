import { useEffect, useId, useRef, type ReactNode } from 'react'
import styles from './Modal.module.css'

type ModalProps = {
  open: boolean
  title: string
  children: ReactNode
  /** 아래쪽 버튼 */
  actions: ReactNode
  /** Esc를 눌렀을 때도 부릅니다. */
  onClose: () => void
}

// 브라우저의 dialog를 써서, 열려 있는 동안 뒤쪽 화면을 조작할 수 없습니다.
export default function Modal({ open, title, children, actions, onClose }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      className={styles.modal}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <h2 id={titleId}>{title}</h2>
      <div className={styles.body}>{children}</div>
      <div className={styles.actions}>{actions}</div>
    </dialog>
  )
}
