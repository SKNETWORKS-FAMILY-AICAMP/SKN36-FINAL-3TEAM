import type { ComponentProps, ReactNode } from 'react'
import RingRing from './RingRing/RingRing'
import styles from './RingRingScene.module.css'

type SceneProps = Pick<ComponentProps<typeof RingRing>, 'motion' | 'size' | 'bubble'> & { pinkBubble?: boolean }

/** 바닥 그림자가 있는 RingRing. 관리자 웹과 같이 쓰는 컴포넌트 안에는 넣지 않습니다. */
export default function RingRingScene({ pinkBubble = false, ...props }: SceneProps) {
  return (
    <span className={`${styles.scene} ${pinkBubble ? styles.pinkBubble : ''}`}>
      <RingRing {...props} />
      <span className={styles.floor} />
    </span>
  )
}

type CardProps = SceneProps & { tone: 'rose' | 'soft' | 'sand'; children: ReactNode }

/** 왼쪽에 글, 오른쪽에 RingRing이 있는 화면 위쪽 카드 */
export function RingRingCard({ tone, children, ...scene }: CardProps) {
  return (
    <div className={`${styles.card} ${styles[tone]}`}>
      <div>{children}</div>
      <RingRingScene size={104} {...scene} />
    </div>
  )
}
