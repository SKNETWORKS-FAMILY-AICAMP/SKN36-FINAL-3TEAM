import { Navigate, Outlet } from 'react-router'
import { useRouteInfo } from '../app/useRouteInfo'
import { useSession } from './context'
import SessionPending from './SessionPending'
import { getHomePath } from './state'

/**
 * 지금 회원 상태에서 열 수 있는 화면인지 확인하고, 아니면 맞는 화면으로 보냅니다.
 * 화면을 안내하는 역할만 합니다. 실제 권한은 서버가 확인합니다.
 */
export default function SessionGate({ allow }: { allow: '/' | '/my' | '/account/deletion-pending' }) {
  const { state } = useSession()
  const info = useRouteInfo()
  const home = getHomePath(state)
  // 약관에 동의하지 않은 회원도 탈퇴는 할 수 있습니다. (security.md 4장)
  const canOpen = home === allow || (home === '/signup/terms' && info?.beforeConsent)

  if (!home) return <SessionPending />
  if (!canOpen) return <Navigate to={home} replace />
  // 다른 계정으로 바뀌면 이전 계정이 입력하거나 본 내용이 남지 않도록 화면을 새로 만듭니다.
  return <Outlet key={state.status === 'member' ? state.info.user?.id : undefined} />
}
