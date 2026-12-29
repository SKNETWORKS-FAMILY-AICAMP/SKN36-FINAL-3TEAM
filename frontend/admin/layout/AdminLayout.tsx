import { useState } from 'react'
import { Link, Outlet, ScrollRestoration, useLocation } from 'react-router'
import nav from '../../src/app/MemberLayout.module.css'
import Brand from '../../src/components/Brand'
import Icon, { type IconName } from '../../src/components/Icon'
import Notice from '../../src/components/Notice'
import { askBeforeLeaving } from '../../src/components/useLeaveGuard'
import { getErrorCode } from '../../src/services/api/client'
import { useAdmin } from '../session/context'
import { getErrorText } from '../text'
import styles from './AdminLayout.module.css'

const menu = [
  { to: '/dashboard', label: '현황', icon: 'grid' },
  { to: '/members', label: '회원', icon: 'user' },
  { to: '/contents', label: '콘텐츠', icon: 'book' },
  { to: '/inquiries', label: '문의', icon: 'mail' },
] as const satisfies readonly { to: string; label: string; icon: IconName }[]

/** 메뉴 배치는 회원 웹과 같습니다. 모바일은 하단 탭, 태블릿은 아이콘 레일, 웹은 사이드 메뉴 */
export default function AdminLayout() {
  const { signOut } = useAdmin()
  const { pathname } = useLocation()
  const [signingOut, setSigningOut] = useState(false)
  const [errorCode, setErrorCode] = useState<string | null>(null)
  // 탈퇴 요청은 회원 메뉴 안에 있습니다.
  const section = pathname.startsWith('/deletions') ? '/members' : `/${pathname.split('/')[1]}`

  async function handleSignOut() {
    setSigningOut(true)
    setErrorCode(null)
    try {
      await signOut()
    } catch (error) {
      setErrorCode(getErrorCode(error))
      setSigningOut(false)
    }
  }

  return (
    <div className={`${nav.layout} ${nav.withMenu}`}>
      <a className={nav.skip} href="#main">본문으로 건너뛰기</a>
      <nav className={nav.nav} aria-label="관리자 메뉴">
        <div className={nav.railBrand}><Brand short /></div>
        <div className={nav.sideBrand}><Brand /></div>
        <ul>
          {menu.map(({ to, label, icon }) => (
            <li key={to}>
              <Link to={to} aria-current={section === to ? 'page' : undefined}>
                <span className={nav.navIcon}><Icon name={icon} /></span>
                <span>{label}</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <div className={nav.content}>
        <header className={styles.bar}>
          <div>
            <div className={styles.brand}><Brand /></div>
            <p>관리자 전용 웹</p>
          </div>
          <button type="button" disabled={signingOut} onClick={() => askBeforeLeaving(() => void handleSignOut())}>로그아웃</button>
        </header>
        <main id="main" className={nav.main} tabIndex={-1}>
          <div className={styles.page}>
            {errorCode && <Notice kind="alert">{getErrorText(errorCode)}</Notice>}
            <Outlet />
          </div>
        </main>
      </div>
      <ScrollRestoration />
    </div>
  )
}
