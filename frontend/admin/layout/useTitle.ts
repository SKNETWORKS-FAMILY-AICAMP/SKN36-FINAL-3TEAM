import { useEffect } from 'react'

/** 브라우저 탭 제목. 회원 이메일이나 ID는 넣지 않습니다. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = `${title} | United Pilates AI 관리자`
  }, [title])
}
