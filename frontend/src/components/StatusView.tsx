import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import Icon from './Icon'
import styles from './StatusView.module.css'

export function LoadingView() {
  const { t } = useTranslation()
  return (
    <div className={styles.status} role="status">
      <span className={styles.spinner} aria-hidden="true" />
      <p>{t('status.loading')}</p>
    </div>
  )
}

type MessageViewProps = {
  /** empty: 데이터 없음·안내, error: 오류 */
  kind: 'empty' | 'error'
  title: string
  description?: string
  action?: ReactNode
}

export function MessageView({ kind, title, description, action }: MessageViewProps) {
  return (
    <div className={styles.status} role={kind === 'error' ? 'alert' : undefined}>
      <span className={`${styles.icon} ${styles[kind]}`}>
        <Icon name={kind === 'error' ? 'alert' : 'inbox'} size={28} />
      </span>
      <h2>{title}</h2>
      {description && <p className={styles.description}>{description}</p>}
      {action}
    </div>
  )
}
