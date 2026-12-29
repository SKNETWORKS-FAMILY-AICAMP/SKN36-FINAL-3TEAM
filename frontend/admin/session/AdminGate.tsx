import { Navigate, Outlet } from 'react-router'
import LoadError from '../../src/components/LoadError'
import { LoadingView } from '../../src/components/StatusView'
import { useAdmin } from './context'
import { getHomePath } from './state'

/** 지금 상태에서 열 수 없는 화면이면 맞는 화면으로 보냅니다. */
export default function AdminGate({ allow }: { allow: '/login' | '/login/otp' | '/dashboard' }) {
  const { state, refresh } = useAdmin()
  const home = getHomePath(state)

  if (state.status === 'error') return <LoadError code={state.code} onRetry={() => void refresh()} />
  if (!home) return <LoadingView />
  if (home !== allow) return <Navigate to={home} replace />
  // 다른 관리자로 바뀌면 이전 화면의 내용을 남기지 않습니다.
  return <Outlet key={state.status === 'admin' ? state.session.admin.id : undefined} />
}
