import { useTranslation } from 'react-i18next'
import Button from '../components/Button'
import { MessageView } from '../components/StatusView'

/** 화면을 그리다가 오류가 나면 흰 화면 대신 보여 줍니다. */
export default function RouteErrorPage() {
  const { t } = useTranslation()

  return (
    <MessageView
      kind="error"
      heading="h1"
      title={t('page.error')}
      description={t('status.errorDescription')}
      action={<Button onClick={() => window.location.reload()}>{t('action.reload')}</Button>}
    />
  )
}
