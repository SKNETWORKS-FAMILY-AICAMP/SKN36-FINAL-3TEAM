import { createBrowserRouter, Navigate, Outlet, type RouteObject } from 'react-router'
import RouteErrorPage from '../src/pages/RouteErrorPage'
import AdminLayout from './layout/AdminLayout'
import ContentPage from './pages/ContentPage'
import DeletionPage from './pages/DeletionPage'
import DeletionsPage from './pages/DeletionsPage'
import InquiriesPage from './pages/InquiriesPage'
import InquiryPage from './pages/InquiryPage'
import LoginPage from './pages/LoginPage'
import MemberPage from './pages/MemberPage'
import MembersPage from './pages/MembersPage'
import NotFoundPage from './pages/NotFoundPage'
import OtpPage from './pages/OtpPage'
import FaqPage from './pages/FaqPage'
import PreparingPage from './pages/PreparingPage'
import AdminGate from './session/AdminGate'
import AdminProvider from './session/AdminProvider'

const routes: RouteObject[] = [
  { path: '/', element: <Navigate to="/members" replace /> },
  { element: <AdminGate allow="/login" />, children: [{ path: '/login', element: <LoginPage /> }] },
  { element: <AdminGate allow="/login/otp" />, children: [{ path: '/login/otp', element: <OtpPage /> }] },
  {
    element: <AdminGate allow="/members" />,
    children: [
      {
        element: <AdminLayout />,
        children: [
          { path: '/members', element: <MembersPage /> },
          { path: '/members/:userId', element: <MemberPage /> },
          { path: '/deletions', element: <DeletionsPage /> },
          { path: '/deletions/:requestId', element: <DeletionPage /> },
          // TODO(PENDING): 운영 지표의 집계 원천이 확정되면 연결
          { path: '/dashboard', element: <PreparingPage title="운영 현황" /> },
          { path: '/contents', element: <ContentPage /> },
          { path: '/contents/faqs', element: <FaqPage /> },
          { path: '/inquiries', element: <InquiriesPage /> },
          { path: '/inquiries/:inquiryId', element: <InquiryPage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]

// TODO(TEMP): 개발용 /dev. 실제 관리자 로그인으로 모든 화면을 확인할 수 있으면 삭제
// 개발할 때만 열리는 확인용 화면입니다. 빌드 결과에는 들어가지 않습니다.
if (import.meta.env.DEV) {
  routes.push({
    path: '/dev',
    lazy: async () => ({ Component: (await import('./dev/DevPage')).default }),
  })
}

export const router = createBrowserRouter([
  {
    element: <AdminProvider><Outlet /></AdminProvider>,
    errorElement: <RouteErrorPage />,
    hydrateFallbackElement: <></>,
    children: routes,
  },
])
