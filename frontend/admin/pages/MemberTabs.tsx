import { NavLink } from 'react-router'
import styles from './Members.module.css'

/** 회원 메뉴 안의 두 화면 */
export default function MemberTabs() {
  return (
    <nav className={styles.tabs} aria-label="회원 관리">
      <NavLink to="/members">회원 목록</NavLink>
      <NavLink to="/deletions">탈퇴 요청</NavLink>
    </nav>
  )
}
