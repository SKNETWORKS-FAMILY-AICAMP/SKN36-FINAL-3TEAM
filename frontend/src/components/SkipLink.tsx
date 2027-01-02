import type { ReactNode } from 'react'

/**
 * 본문으로 건너뛰는 링크. 주소에 #main을 붙이면 브라우저가 라우터 모르게 방문 기록을 하나 더 만들어,
 * 뒤로 가기가 다른 화면으로 가고 쓰던 글을 묻는 창이 뜨지 않습니다. 그래서 초점만 옮깁니다.
 */
export default function SkipLink({ className, children }: { className: string; children: ReactNode }) {
  return (
    <a
      className={className}
      href="#main"
      onClick={(event) => {
        event.preventDefault()
        document.getElementById('main')?.focus()
      }}
    >
      {children}
    </a>
  )
}
