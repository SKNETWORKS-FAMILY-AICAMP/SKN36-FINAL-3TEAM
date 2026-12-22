import { Outlet, ScrollRestoration } from 'react-router'
import studio from '../assets/studio.svg'
import LanguageSelect from '../components/LanguageSelect'
import styles from './AuthLayout.module.css'
import { useDocumentTitle } from './useRouteInfo'

// TODO(TEMP): assets/studio.svg는 임시 그림. 사용이 허락된 기구 사진을 받으면 교체
/** 시작·로그인 화면. 태블릿과 웹에서는 왼쪽에 그림을 둡니다. */
export default function AuthLayout() {
  useDocumentTitle()

  return (
    <div className={styles.layout}>
      <img className={styles.picture} src={studio} alt="" />
      <div className={styles.side}>
        <header className={styles.header}>
          <LanguageSelect />
        </header>
        <main className={styles.main}>
          <Outlet />
        </main>
      </div>
      <ScrollRestoration />
    </div>
  )
}
