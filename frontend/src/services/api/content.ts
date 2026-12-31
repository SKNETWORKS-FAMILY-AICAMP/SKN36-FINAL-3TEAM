import type { Motion, MotionDetail } from '../../types/content'
import { getErrorCode, request } from './client'

// TODO(TEMP): 콘텐츠 API가 없는 동안 쓰는 테스트 동작. 확정된 동작 ID가 아님
// .env.development.local에 VITE_USE_TEST_MOTION=true를 적은 컴퓨터에서만 보이고, 운영 빌드에는 들어가지 않습니다.
const testMotions: Motion[] = [
  { motionId: 'reformer-001', name: 'Footwork (Parallel Heels)', apparatus: 'reformer' },
]

export async function getMotions(): Promise<Motion[]> {
  try {
    return await loadMotionPages(new URLSearchParams())
  } catch (error) {
    const useTestMotion = import.meta.env.DEV && import.meta.env.VITE_USE_TEST_MOTION === 'true'
    if (useTestMotion && getErrorCode(error) === 'NOT_FOUND') return testMotions
    throw error
  }
}

type MotionPage = { items: Motion[]; pageSize: number; total: number }

async function loadMotionPages(params: URLSearchParams): Promise<Motion[]> {
  const query = params.toString()
  const first = await request<MotionPage>('GET', query ? `/contents?${query}` : '/contents')
  const items = [...first.items]
  const pages = Math.ceil(first.total / first.pageSize)
  for (let page = 2; page <= pages; page += 1) {
    params.set('page', String(page))
    const result = await request<MotionPage>('GET', `/contents?${params}`)
    items.push(...result.items)
  }
  return items
}

/** 서버가 받는 검색어의 최대 길이 */
export const MAX_QUERY_LENGTH = 200

export function searchMotions(query: string): Promise<Motion[]> {
  return loadMotionPages(new URLSearchParams({ q: query, pageSize: '100' }))
}

export function getMotion(motionId: string): Promise<MotionDetail> {
  return request<MotionDetail>('GET', `/contents/${encodeURIComponent(motionId)}`)
}
