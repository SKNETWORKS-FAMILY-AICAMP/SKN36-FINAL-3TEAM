import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation } from 'react-router'
import Brand from '../components/Brand'
import Icon, { type IconName } from '../components/Icon'
import KeepScroll from '../components/KeepScroll'
import SkipLink from '../components/SkipLink'
import Chatbot from '../features/chatbot/Chatbot'
import styles from './MemberLayout.module.css'
import TopBar from './TopBar'
import type { LayoutActions } from './useFocusMode'
import { useDocumentTitle, useRouteInfo } from './useRouteInfo'

const menu = [
  { section: 'my', to: '/my', labelKey: 'nav.my', icon: 'home' },
  { section: 'content', to: '/content', labelKey: 'nav.content', icon: 'book' },
  { section: 'practice', to: '/practice', labelKey: 'nav.practice', icon: 'mic' },
] as const satisfies readonly { section: string; to: string; labelKey: string; icon: IconName }[]

/** 웹의 사이드 메뉴 아래에만 보입니다. */
const links = [
  { to: '/my/history', labelKey: 'page.history' },
  { to: '/settings', labelKey: 'page.settings' },
  { to: '/help', labelKey: 'page.help' },
] as const

/** 로그인한 회원 화면. 모바일은 하단 탭, 태블릿은 아이콘 레일, 웹은 사이드 메뉴 */
export default function MemberLayout() {
  const { t } = useTranslation()
  const info = useRouteInfo()
  const { pathname, key } = useLocation()
  /** 녹음이나 분석 중이라 화면이 메뉴를 숨겨 달라고 한 상태 */
  const [isFocused, setIsFocused] = useState(false)
  /** 화면이 정한 상단 이름 */
  const [headerTitle, setHeaderTitle] = useState('')
  const actions = useMemo<LayoutActions>(() => ({ setFocusMode: setIsFocused, setHeaderTitle }), [])
  const showMenu = !info?.hideMenu && !isFocused
  // 아래쪽 링크의 화면이면 "현재 페이지"는 그 링크에만 표시하고, 위 메뉴는 속한 메뉴라는 표시(true)만 남깁니다.
  const sectionCurrent = links.some(({ to }) => to === pathname) ? 'true' : 'page'
  useDocumentTitle()

  return (
    <div className={`${styles.layout} ${showMenu ? styles.withMenu : ''}`}>
      <SkipLink className={styles.skip}>{t('nav.skip')}</SkipLink>

      {showMenu && (
        <nav className={styles.nav} aria-label={t('nav.main')}>
          <div className={styles.brand}><Brand /></div>
          <ul>
            {menu.map(({ section, to, labelKey, icon }) => (
              <li key={to}>
                <Link to={to} aria-current={info?.section === section ? sectionCurrent : undefined}>
                  <span className={styles.navIcon}><Icon name={icon} /></span>
                  <span className={styles.navLabel}>{t(labelKey)}</span>
                </Link>
              </li>
            ))}
          </ul>
          <ul className={styles.links}>
            {links.map(({ to, labelKey }) => (
              <li key={to}>
                <Link to={to} aria-current={pathname === to ? 'page' : undefined}>{t(labelKey)}</Link>
              </li>
            ))}
          </ul>
        </nav>
      )}

      <div className={styles.content}>
        <TopBar title={headerTitle} backOnly={!showMenu} />
        <main id="main" className={styles.main} tabIndex={-1}>
          <Outlet context={actions} />
        </main>
      </div>

      {/* 화면을 옮겨도 대화가 남도록 지우지 않고 숨기기만 합니다. */}
      <div className={styles.chatbot} hidden={info?.hideChatbot || isFocused}>
        <Chatbot screenKey={key} />
      </div>
      <KeepScroll />
    </div>
  )
}
