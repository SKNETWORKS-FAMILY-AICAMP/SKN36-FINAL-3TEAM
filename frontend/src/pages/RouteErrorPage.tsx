import { useTranslation } from 'react-i18next'
import Button from '../components/Button'
import RingRingScene from '../components/RingRingScene'
import { MessageView } from '../components/StatusView'
import styles from './RouteErrorPage.module.css'

/** 화면을 그리다가 오류가 나면 흰 화면 대신 보여 줍니다. */
export default function RouteErrorPage() {
  const { t } = useTranslation()

  return (
    <MessageView
      kind="error"
      picture={<RingRingScene motion="contentsError" />}
      heading="h1"
      title={t('page.error')}
      description={t('status.errorDescription')}
      action={
        <div className={styles.actions}>
          <Button onClick={() => window.location.reload()}>{t('action.reload')}</Button>
          {/* 이 화면에서만 계속 오류가 나면 새로고침으로는 벗어날 수 없습니다. */}
          <Button variant="secondary" onClick={() => window.location.assign('/')}>{t('action.goToStart')}</Button>
        </div>
      }
    />
  )
}
