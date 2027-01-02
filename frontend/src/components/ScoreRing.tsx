import type { CSSProperties } from 'react'
import { formatScore } from './format'
import styles from './ScoreRing.module.css'

/** 점수만큼 채운 고리. 작은 고리는 숫자만 씁니다. 점수가 없으면 빈 고리에 줄표를 보여 줍니다. */
export default function ScoreRing({ score, large = false }: { score: number | null; large?: boolean }) {
  return (
    <span
      className={`${styles.ring} ${large ? styles.large : ''}`}
      style={{ '--score': score ?? 0 } as CSSProperties}
    >
      {large ? formatScore(score) : (score ?? '—')}
    </span>
  )
}
