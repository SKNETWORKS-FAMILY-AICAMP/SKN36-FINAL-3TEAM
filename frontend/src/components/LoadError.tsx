import { useTranslation } from 'react-i18next'
import Button from './Button'
import { MessageView } from './StatusView'

/** 화면에 필요한 값을 불러오지 못했을 때 */
export default function LoadError({ onRetry }: { onRetry: () => void }) {
  const { t } = useTranslation()
  return (
    <MessageView
      kind="error"
      title={t('status.loadErrorTitle')}
      description={t('status.connectionDescription')}
      action={<Button onClick={onRetry}>{t('action.retry')}</Button>}
    />
  )
}
