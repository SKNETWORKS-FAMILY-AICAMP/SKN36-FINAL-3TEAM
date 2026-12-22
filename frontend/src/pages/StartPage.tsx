import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../components/Button'
import styles from './StartPage.module.css'

// 임시 시작 화면입니다. 서비스 소개는 회원 인증 화면을 만들 때 넣습니다.
export default function StartPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()

  return (
    <div className={styles.start}>
      <h1>{t('page.start')}</h1>
      <p>{t('start.description')}</p>
      <Button onClick={() => void navigate('/login')}>{t('start.action')}</Button>
    </div>
  )
}
