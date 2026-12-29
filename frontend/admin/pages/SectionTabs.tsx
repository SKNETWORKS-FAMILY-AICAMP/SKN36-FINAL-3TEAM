import { NavLink } from 'react-router'
import styles from './Members.module.css'

const sections = {
  members: { label: '회원 관리', tabs: [['/members', '회원 목록'], ['/deletions', '탈퇴 요청']] },
  contents: { label: '콘텐츠 관리', tabs: [['/contents', '동작·큐잉'], ['/contents/faqs', 'FAQ']] },
} as const

/** 메뉴 하나에 들어 있는 두 화면 */
export default function SectionTabs({ section }: { section: keyof typeof sections }) {
  const { label, tabs } = sections[section]
  return (
    <nav className={styles.tabs} aria-label={label}>
      {tabs.map(([to, name]) => <NavLink key={to} to={to} end>{name}</NavLink>)}
    </nav>
  )
}
