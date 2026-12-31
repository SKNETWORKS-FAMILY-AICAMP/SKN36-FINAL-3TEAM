import type { ReactNode } from 'react'
import base from './assets/base.svg'
import happy from './assets/happy.svg'
import pop from './assets/pop.svg'
import huhPop from './assets/huh-pop.svg'
import happyPop from './assets/happy-pop.svg'
import cheer from './assets/cheer.svg'
import face from './assets/face.svg'
import styles from './RingRing.module.css'

const motions = {
  start: pop,
  login: pop,
  loginError: pop,
  still: pop,
  myPage: pop,
  history: pop,
  cheer: cheer,
  contentsError: huhPop,
  contentsTablet: pop,
  search: pop,
  noResult: huhPop,
  practice: pop,
  review: happyPop,
  analyzing: pop,
  unclear: huhPop,
  failed: pop,
  chat: pop,
  help: pop,
  delete: pop,
  deletionPending: pop,
}

export type RingRingMotion = keyof typeof motions

type Props = {
  motion?: RingRingMotion
  /** 캐릭터 높이(px). 너비는 비율대로 정해집니다. */
  size?: number
  /** 화면 낭독기용 설명. 꾸밈이면 비워 둡니다. */
  label?: string
  /** 머리 위 말풍선. 번역한 문구를 넣습니다. */
  bubble?: ReactNode
}

export default function RingRing({ motion = 'still', size = 160, label = '', bubble }: Props) {
  const image = (
    <img
      className={`${styles.ringring} ${styles[motion]}`}
      src={motions[motion]}
      alt={label}
      style={{ height: size, width: (size * 527) / 652 }}
    />
  )
  if (!bubble) return image
  return (
    <div className={styles.wrap}>
      <div className={`${styles.bubble} ${motion === 'cheer' ? styles.bubbleBounce : ''}`}>{bubble}</div>
      {image}
    </div>
  )
}

/** 점수 결과용. 85점 이상, 60~84점, 60점 미만의 동작이 다릅니다. */
export function RingRingScore({ score, size = 270, children }: { score: number; size?: number; children?: ReactNode }) {
  const tier = score >= 85 ? 'scoreHigh' : score >= 60 ? 'scoreMid' : 'scoreLow'
  return (
    <div className={`${styles.score} ${styles[tier]}`} style={{ height: size, width: (size * 527) / 652 }}>
      <img className={styles.ringring} src={score >= 60 ? happy : base} alt="" style={{ height: size, width: '100%' }} />
      <div className={styles.scoreLabel}>{children}</div>
    </div>
  )
}

/** 챗봇 버튼, 말풍선 옆에 쓰는 얼굴 아이콘 */
export function RingRingFace({ size = 32 }: { size?: number }) {
  return <img src={face} alt="" width={size} height={size} />
}
