import { useTranslation } from 'react-i18next'
import { Link, Outlet, ScrollRestoration } from 'react-router'
import Brand from '../components/Brand'
import Icon, { type IconName } from '../components/Icon'
import Chatbot from '../features/chatbot/Chatbot'
import styles from './MemberLayout.module.css'
import TopBar from './TopBar'
import { useDocumentTitle, useRouteInfo } from './useRouteInfo'

const menu = [
  { section: 'my', to: '/my', labelKey: 'nav.my', icon: 'home' },
  { section: 'content', to: '/content', labelKey: 'nav.content', icon: 'book' },
  { section: 'practice', to: '/practice', labelKey: 'nav.practice', icon: 'mic' },
] as const satisfies readonly { section: string; to: string; labelKey: string; icon: IconName }[]

/** 로그인한 회원 화면. 모바일은 하단 탭, 태블릿은 아이콘 레일, 웹은 사이드 메뉴 */
export default function MemberLayout() {
  const { t } = useTranslation()
  const info = useRouteInfo()
  const showMenu = !info?.hideMenu
  useDocumentTitle()

  return (
    <div className={`${styles.layout} ${showMenu ? styles.withMenu : ''}`}>
      <a className={styles.skip} href="#main">{t('nav.skip')}</a>

      {showMenu && (
        <nav className={styles.nav} aria-label={t('nav.main')}>
          <div className={styles.railBrand}><Brand short /></div>
          <div className={styles.sideBrand}><Brand /></div>
          <ul>
            {menu.map(({ section, to, labelKey, icon }) => (
              <li key={to}>
                <Link to={to} aria-current={info?.section === section ? 'page' : undefined}>
                  <span className={styles.navIcon}><Icon name={icon} /></span>
                  <span className={styles.navLabel}>{t(labelKey)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}

      <div className={styles.content}>
        {(showMenu || info?.back) && <TopBar />}
        <main id="main" className={styles.main} tabIndex={-1}>
          <Outlet />
        </main>
      </div>

      {/* TODO(PENDING): 챗봇의 번역은 챗봇 담당과 협의한 뒤 적용 */}
      {/* 화면을 옮겨도 대화가 남도록 지우지 않고 숨기기만 합니다. */}
      <div className={styles.chatbot} hidden={info?.hideChatbot}>
        <Chatbot />
      </div>
      <ScrollRestoration />
    </div>
  )
}
