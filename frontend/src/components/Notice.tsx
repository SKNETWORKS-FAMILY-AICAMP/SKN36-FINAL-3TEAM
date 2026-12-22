import type { ReactNode } from 'react'
import styles from './Notice.module.css'

/** 화면 안에 넣는 짧은 안내. alert은 바로 읽어 줘야 하는 오류에 씁니다. */
export default function Notice({ kind = 'info', children }: { kind?: 'info' | 'alert'; children: ReactNode }) {
  return (
    <p className={`${styles.notice} ${styles[kind]}`} role={kind === 'alert' ? 'alert' : undefined}>
      {children}
    </p>
  )
}
