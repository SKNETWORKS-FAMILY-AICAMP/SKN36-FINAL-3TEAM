import type { CueHint, Motion, MotionDetail } from '../../types/content'
import { getErrorCode, request, useMock } from './client'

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

/**
 * 난이도별 예시 문장과 키워드. 준비되지 않았으면 null
 * TODO(INTEGRATION): 회원용 콘텐츠 API가 큐잉 문장을 보내면 연결. 지금은 보내지 않아 Mock의 시안 예시만 있음
 */
export async function getCueHint(motionId: string): Promise<CueHint | null> {
  // DEV를 여기에도 적어야 예시 문장이 운영 빌드에 들어가지 않습니다.
  if (!import.meta.env.DEV || !useMock) return null
  const { mockCueHints } = await import('../../mocks/practice')
  return mockCueHints[motionId] ?? null
}
