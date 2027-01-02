import { useId, type ComponentProps } from 'react'
import Icon from './Icon'
import styles from './TextField.module.css'

type TextFieldProps = Omit<ComponentProps<'input'>, 'id'> & {
  label: string
  hint?: string
  error?: string
  /** 어느 칸이 틀렸는지 알 수 없을 때, 글 없이 테두리만 바꿉니다. */
  invalid?: boolean
}

export default function TextField({ label, hint, error, invalid = false, ...props }: TextFieldProps) {
  const id = useId()
  const hintId = `${id}-hint`
  const errorId = `${id}-error`
  const describedBy = [hint && hintId, error && errorId].filter(Boolean).join(' ')

  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <input
        {...props}
        id={id}
        aria-invalid={error || invalid ? true : undefined}
        aria-describedby={describedBy || undefined}
      />
      {hint && <p id={hintId} className={styles.hint}>{hint}</p>}
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          <Icon name="alert" size={18} />
          {error}
        </p>
      )}
    </div>
  )
}
