import { getMotions } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import type { Motion } from '../../types/content'

export type Motions = {
  /** 아직 받지 못했거나 콘텐츠 API에 오류가 있으면 null */
  items: Motion[] | null
  failed: boolean
}

/**
 * 기록에 이름을 붙일 동작 목록. 회원 기록과 따로 불러오므로,
 * 콘텐츠를 받지 못해도 기록과 점수는 그대로 보입니다.
 */
export function useMotions(): Motions {
  const motions = useLoad(getMotions)
  return {
    items: motions.status === 'ready' ? motions.data : null,
    failed: motions.status === 'error',
  }
}
