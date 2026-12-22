import type { ReactNode } from 'react'
import { useRouteInfo } from '../app/useRouteInfo'
import styles from './PageTitle.module.css'

/** 화면 제목. 모바일 상단에 이미 이름이 나오는 화면에서는 눈에 보이지 않게 합니다. */
export default function PageTitle({ children }: { children: ReactNode }) {
  const info = useRouteInfo()
  return <h1 className={info?.back ? styles.shownInTopBar : undefined}>{children}</h1>
}
