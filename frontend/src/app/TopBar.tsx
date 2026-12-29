import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { generatePath, Link, useNavigate, useParams } from 'react-router'
import Brand from '../components/Brand'
import Icon from '../components/Icon'
import LanguageSelect from '../components/LanguageSelect'
import SearchForm from '../components/SearchForm'
import { askBeforeLeaving } from '../components/useLeaveGuard'
import { useSession } from '../session/context'
import styles from './TopBar.module.css'
import { useRouteInfo } from './useRouteInfo'

function BackButton({ parent }: { parent: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const params = useParams()

  // TODO(LATER): 뒤로 가기를 항상 상위 화면으로 보낼지 디자인 최종 검수 때 정해서 통일
  function goBack() {
    // 주소를 직접 열어서 이전 화면이 없으면 상위 화면으로 갑니다.
    const hasPrevious = (window.history.state?.idx ?? 0) > 0
    void (hasPrevious ? navigate(-1) : navigate(generatePath(parent, params), { replace: true }))
  }

  return (
    <button type="button" className={styles.back} aria-label={t('action.back')} onClick={goBack}>
      <Icon name="back" />
    </button>
  )
}

function AccountMenu() {
  const { t } = useTranslation()
  const { signOut } = useSession()
  const [open, setOpen] = useState(false)
  const [failed, setFailed] = useState(false)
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

  async function handleSignOut() {
    setFailed(false)
    try {
      await signOut()
    } catch {
      setFailed(true)
    }
  }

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
        <Link to="/settings" onClick={() => setOpen(false)}>{t('topbar.settings')}</Link>
        <Link to="/help" onClick={() => setOpen(false)}>{t('topbar.help')}</Link>
        <LanguageSelect />
        <button type="button" onClick={() => askBeforeLeaving(() => void handleSignOut())}>{t('action.signOut')}</button>
        {failed && <p role="alert">{t('error.SERVER_ERROR')}</p>}
      </div>
    </div>
  )
}

export default function TopBar() {
  const { t } = useTranslation()
  const info = useRouteInfo()

  // 뒤로 가기가 있는 화면: 모바일은 뒤로 가기와 이름, 태블릿·웹은 검색
  return (
    <header className={`${styles.bar} ${info?.back ? styles.subPage : ''} ${info?.hideMenu ? styles.noMenu : ''}`}>
      {info?.back && (
        <div className={styles.backTitle}>
          <BackButton parent={info.back} />
          <span aria-hidden="true">{t(info.titleKey)}</span>
        </div>
      )}
      {!info?.hideMenu && (
        <>
          <div className={styles.brand}><Brand /></div>
          <div className={styles.search}><SearchForm /></div>
          <AccountMenu />
        </>
      )}
    </header>
  )
}
