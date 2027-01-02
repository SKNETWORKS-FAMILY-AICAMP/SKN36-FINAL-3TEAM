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
  /** 화면 전체를 대신할 때는 h1 */
  heading?: 'h1' | 'h2'
  description?: string
  /** 아이콘 대신 보여 줄 그림. 회원 화면은 RingRingScene을 넣습니다. */
  picture?: ReactNode
  action?: ReactNode
}

export function MessageView({ kind, title, heading: Heading = 'h2', description, picture, action }: MessageViewProps) {
  return (
    <div className={`${styles.status} ${picture ? styles.withPicture : ''}`} role={kind === 'error' ? 'alert' : undefined}>
      {picture ?? (
        <span className={`${styles.icon} ${styles[kind]}`}>
          <Icon name={kind === 'error' ? 'alert' : 'inbox'} size={28} />
        </span>
      )}
      <Heading>{title}</Heading>
      {description && <p className={styles.description}>{description}</p>}
      {action}
    </div>
  )
}
