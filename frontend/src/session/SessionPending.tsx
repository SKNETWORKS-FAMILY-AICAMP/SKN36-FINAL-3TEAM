import { useTranslation } from 'react-i18next'
import LoadError from '../components/LoadError'
import { LoadingView } from '../components/StatusView'
import { useSession } from './context'

/** 회원 상태를 확인하는 동안, 또는 확인하지 못했을 때 */
export default function SessionPending() {
  const { t } = useTranslation()
  const { state, refresh } = useSession()

  if (state.status !== 'error') return <LoadingView />
  return <LoadError code={state.code} title={t('status.connectionTitle')} onRetry={() => void refresh()} />
}
