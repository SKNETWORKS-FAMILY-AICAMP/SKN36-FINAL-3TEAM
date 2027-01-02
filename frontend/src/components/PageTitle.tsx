import type { ReactNode } from 'react'

/** 화면 제목. 상단 이름이나 그림 카드가 제목을 대신하는 화면에서는 hidden으로 눈에 보이지 않게 둡니다. */
export default function PageTitle({ hidden = false, children }: { hidden?: boolean; children: ReactNode }) {
  return <h1 className={hidden ? 'visually-hidden' : undefined}>{children}</h1>
}
