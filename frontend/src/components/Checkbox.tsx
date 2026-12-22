import type { ComponentProps, ReactNode } from 'react'
import styles from './Checkbox.module.css'

type CheckboxProps = Omit<ComponentProps<'input'>, 'type' | 'children'> & { label: ReactNode }

export default function Checkbox({ label, ...props }: CheckboxProps) {
  return (
    <label className={styles.checkbox}>
      <input {...props} type="checkbox" />
      <span>{label}</span>
    </label>
  )
}
