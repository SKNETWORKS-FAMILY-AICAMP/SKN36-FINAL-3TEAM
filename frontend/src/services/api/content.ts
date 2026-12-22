import type { Motion } from '../../types/content'
import { request } from './client'

// TODO(PENDING): 임시 주소. 콘텐츠 목록 API가 확정되면 맞춰서 수정
export function getMotions() {
  return request<{ items: Motion[] }>('GET', '/contents').then(({ items }) => items)
}
