import type { Motion } from '../../types/content'
import { getErrorCode, request } from './client'

// TODO(TEMP): 콘텐츠 API가 없는 동안 쓰는 테스트 동작. 확정된 동작 ID가 아님
// .env.development.local에 VITE_USE_TEST_MOTION=true를 적은 컴퓨터에서만 보이고, 운영 빌드에는 들어가지 않습니다.
const testMotions: Motion[] = [
  { motionId: 'reformer-001', name: 'Footwork (Parallel Heels)', apparatus: 'reformer' },
]

// TODO(PENDING): 임시 주소. 콘텐츠 목록 API가 확정되면 맞춰서 수정
export async function getMotions(): Promise<Motion[]> {
  try {
    return (await request<{ items: Motion[] }>('GET', '/contents')).items
  } catch (error) {
    const useTestMotion = import.meta.env.DEV && import.meta.env.VITE_USE_TEST_MOTION === 'true'
    if (useTestMotion && getErrorCode(error) === 'NOT_FOUND') return testMotions
    throw error
  }
}

export async function searchMotions(query: string): Promise<Motion[]> {
  const params = new URLSearchParams({ q: query, pageSize: '100' })
  type SearchPage = { items: Motion[]; pageSize: number; total: number }
  const first = await request<SearchPage>('GET', `/contents?${params}`)
  const items = [...first.items]
  const pages = Math.ceil(first.total / first.pageSize)
  for (let page = 2; page <= pages; page += 1) {
    params.set('page', String(page))
    const result = await request<SearchPage>('GET', `/contents?${params}`)
    items.push(...result.items)
  }
  return items
}
