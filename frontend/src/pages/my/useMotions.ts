import { getMotions } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import type { Motion } from '../../types/content'

export type Motions = {
  /** 아직 받지 못했거나 콘텐츠 API에 오류가 있으면 null */
  items: Motion[] | null
  failed: boolean
}

const KEEP_TIME = 60 * 1000
let kept: { motions: Promise<Motion[]>; until: number } | null = null

/**
 * 마이페이지와 연습 기록을 오갈 때 같은 목록을 다시 받지 않게 1분 동안 함께 씁니다.
 * 목록은 모든 회원에게 같습니다. 실패한 응답은 남기지 않아 다음 화면에서 다시 받습니다.
 */
function loadMotions() {
  if (kept && Date.now() < kept.until) return kept.motions
  const next = { motions: getMotions(), until: Date.now() + KEEP_TIME }
  kept = next
  next.motions.catch(() => {
    if (kept === next) kept = null
  })
  return next.motions
}

/**
 * 기록에 이름을 붙일 동작 목록. 회원 기록과 따로 불러오므로,
 * 콘텐츠를 받지 못해도 기록과 점수는 그대로 보입니다.
 */
export function useMotions(): Motions {
  const motions = useLoad(loadMotions)
  return {
    items: motions.status === 'ready' ? motions.data : null,
    failed: motions.status === 'error',
  }
}
