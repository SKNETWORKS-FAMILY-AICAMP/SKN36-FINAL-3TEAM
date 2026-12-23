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
