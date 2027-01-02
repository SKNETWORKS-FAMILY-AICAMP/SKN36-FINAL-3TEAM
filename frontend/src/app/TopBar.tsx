import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { generatePath, Link, useLocation, useParams } from 'react-router'
import BackTextButton from '../components/BackTextButton'
import Icon from '../components/Icon'
import LanguageSelect from '../components/LanguageSelect'
import SearchForm from '../components/SearchForm'
import { useErrorMessage } from '../components/useErrorMessage'
import { useGoBack } from '../components/useGoBack'
import { useSignOut } from '../components/useSignOut'
import { useSession } from '../session/context'
import styles from './TopBar.module.css'
import { useRouteInfo } from './useRouteInfo'

function BackButton({ parent }: { parent: string }) {
  const { t } = useTranslation()
  // TODO(LATER): 뒤로 가기를 항상 상위 화면으로 보낼지 디자인 최종 검수 때 정해서 통일
  const goBack = useGoBack()
  const params = useParams()

  return (
    <BackTextButton onClick={() => goBack(generatePath(parent, params))}>{t('action.back')}</BackTextButton>
  )
}

function AccountMenu() {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const { signOut } = useSession()
  const [open, setOpen] = useState(false)
  // 나가기 확인 창을 누르면 메뉴가 닫힙니다. 로그아웃하지 못했으면 다시 열어 이유를 보여 줍니다.
  const { signingOut, errorCode, startSignOut } = useSignOut(signOut, () => setOpen(true))
  const containerRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return

    function closeOnOutsideClick(event: PointerEvent) {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false)
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      setOpen(false)
      buttonRef.current?.focus()
    }

    document.addEventListener('pointerdown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])

  return (
    <div ref={containerRef} className={styles.account}>
      <button
        ref={buttonRef}
        type="button"
        className={styles.avatar}
        aria-label={t('topbar.account')}
        aria-expanded={open}
        aria-controls="account-menu"
        onClick={() => setOpen((wasOpen) => !wasOpen)}
      >
        <Icon name="user" size={26} />
      </button>
      <div id="account-menu" className={styles.menu} hidden={!open}>
        <Link to="/settings" onClick={() => setOpen(false)}>{t('page.settings')}</Link>
        <Link to="/help" onClick={() => setOpen(false)}>{t('page.help')}</Link>
        <LanguageSelect />
        <button type="button" disabled={signingOut} onClick={startSignOut}>{t('action.signOut')}</button>
        {errorCode && <p role="alert">{toMessage(errorCode)}</p>}
      </div>
    </div>
  )
}

/**
 * 통합검색과 프로필은 늘 위에 있고, 상위 화면이 있으면 앞에 뒤로 가기와 이름이 붙습니다.
 * 모바일의 하위 화면은 좁아서 뒤로 가기와 이름만 보여 줍니다. title이 있으면 이름 대신 씁니다.
 */
export default function TopBar({ title, backOnly }: {
  title: string
  /** 녹음과 분석 중처럼 메뉴를 숨긴 화면. 뒤로 가기만 남깁니다. */
  backOnly: boolean
}) {
  const { t } = useTranslation()
  const info = useRouteInfo()
  const { pathname } = useLocation()

  return (
    <header className={`${styles.bar} ${info?.back ? styles.subPage : ''}`}>
      {info?.back && (
        <>
          <BackButton parent={info.back} />
          <span className={styles.title}>{title || (info.headerKey && t(info.headerKey))}</span>
        </>
      )}
      {!backOnly && (
        <>
          <div className={styles.search}><SearchForm /></div>
          {/* key를 바꿔서, 뒤로 가기처럼 메뉴를 누르지 않고 화면을 옮겨도 열린 메뉴를 닫습니다. */}
          <AccountMenu key={pathname} />
        </>
      )}
    </header>
  )
}
