import { useTranslation } from 'react-i18next'
import Button from '../components/Button'
import { LoadingView, MessageView } from '../components/StatusView'
import { useSession } from './context'

/** 회원 상태를 확인하는 동안, 또는 확인하지 못했을 때 */
export default function SessionPending() {
  const { t } = useTranslation()
  const { state, refresh } = useSession()

  if (state.status === 'loading') return <LoadingView />
  return (
    <MessageView
      kind="error"
      title={t('status.connectionTitle')}
      description={t('status.connectionDescription')}
      action={<Button onClick={() => void refresh()}>{t('action.retry')}</Button>}
    />
  )
}
