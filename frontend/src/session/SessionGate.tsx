import { Navigate, Outlet } from 'react-router'
import { useSession } from './context'
import SessionPending from './SessionPending'
import { getHomePath } from './state'

/**
 * 지금 회원 상태에서 열 수 있는 화면인지 확인하고, 아니면 맞는 화면으로 보냅니다.
 * 화면을 안내하는 역할만 합니다. 실제 권한은 서버가 확인합니다.
 */
export default function SessionGate({ allow }: { allow: '/' | '/my' | '/account/deletion-pending' }) {
  const home = getHomePath(useSession().state)

  if (!home) return <SessionPending />
  if (home !== allow) return <Navigate to={home} replace />
  return <Outlet />
}
