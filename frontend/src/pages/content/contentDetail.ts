import { request } from '../../services/api/client'
import type { Motion } from '../../types/content'

type MotionDetail = Motion & {
  videoUrl: string | null
  captionsUrl?: string | null
  englishScript?: string | null
  source?: {
    title: string
    edition: string
    pageStart: number
    pageEnd: number
  }
}

export function getMotion(motionId: string): Promise<MotionDetail> {
  return request<MotionDetail>('GET', `/contents/${encodeURIComponent(motionId)}`)
}
