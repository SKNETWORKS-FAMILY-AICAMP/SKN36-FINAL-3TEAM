import { useTranslation } from 'react-i18next'
import { Outlet, ScrollRestoration, useLocation, useNavigate } from 'react-router'
import BackTextButton from '../components/BackTextButton'
import LanguageSelect from '../components/LanguageSelect'
import styles from './AuthLayout.module.css'
import { useDocumentTitle } from './useRouteInfo'

/** 시작·로그인 화면. 둘 다 언어를 고를 수 있고, 로그인 화면은 시작 화면으로 돌아갈 수 있습니다. */
export default function AuthLayout() {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const isStart = pathname === '/'
  useDocumentTitle()

  return (
    <div className={styles.layout}>
      <header className={isStart ? styles.startHeader : styles.header}>
        {isStart
          ? <LanguageSelect asButtons />
          : (
            <>
              <BackTextButton onClick={() => void navigate('/')}>{t('action.back')}</BackTextButton>
              <LanguageSelect />
            </>
          )}
      </header>
      <main className={styles.main}>
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  )
}
