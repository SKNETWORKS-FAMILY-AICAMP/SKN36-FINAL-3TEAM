import type { ReactNode } from 'react'
import { createBrowserRouter, Navigate, Outlet, type RouteObject } from 'react-router'
import ContentDetailPage from '../pages/content/ContentDetailPage'
import ContentsPage from '../pages/content/ContentsPage'
import DeletionPendingPage from '../pages/DeletionPendingPage'
import LoginPage from '../pages/login/LoginPage'
import HelpPage from '../pages/HelpPage'
import HistoryPage from '../pages/my/HistoryPage'
import MyPage from '../pages/my/MyPage'
import InquiriesPage from '../pages/my/InquiriesPage'
import NotFoundPage from '../pages/NotFoundPage'
import PracticePage from '../pages/practice/PracticePage'
import PreparingPage from '../pages/PreparingPage'
import RecordPage from '../pages/record/RecordPage'
import RouteErrorPage from '../pages/RouteErrorPage'
import SearchPage from '../pages/SearchPage'
import StartPage from '../pages/start/StartPage'
import TermsPage from '../pages/terms/TermsPage'
import DeleteAccountPage from '../pages/settings/DeleteAccountPage'
import SettingsPage from '../pages/settings/SettingsPage'
import { useMock } from '../services/api/client'
import SessionGate from '../session/SessionGate'
import SessionProvider from '../session/SessionProvider'
import AuthLayout from './AuthLayout'
import MemberLayout from './MemberLayout'
import PublicLayout from './PublicLayout'
import type { RouteInfo } from './useRouteInfo'

function page(path: string, info: RouteInfo, element: ReactNode): RouteObject {
  return { path, element, handle: info }
}

// SessionGate는 회원 상태에 맞지 않는 화면을 열면 맞는 화면으로 보냅니다.
const routes: RouteObject[] = [
  {
    element: <SessionGate allow="/" />,
    children: [
      {
        element: <AuthLayout />,
        children: [
          page('/', { titleKey: 'page.start' }, <StartPage />),
          page('/login', { titleKey: 'page.login' }, <LoginPage />),
        ],
      },
    ],
  },
  // 가입 대기와 회원 상태를 함께 봐야 해서 화면 안에서 확인합니다.
  page('/signup/terms', { titleKey: 'page.terms' }, <TermsPage />),
  {
    element: <PublicLayout />,
    children: [
      {
        element: <SessionGate allow="/account/deletion-pending" />,
        children: [
          page('/account/deletion-pending', { titleKey: 'page.deletionPending' }, <DeletionPendingPage />),
        ],
      },
      page('*', { titleKey: 'page.notFound' }, <NotFoundPage />),
    ],
  },
  {
    element: <SessionGate allow="/my" />,
    children: [
      {
        element: <MemberLayout />,
        children: [
          page('/my', { titleKey: 'nav.my', section: 'my' }, <MyPage />),
          page('/my/history', { titleKey: 'page.history', headerKey: 'nav.my', section: 'my', back: '/my' }, <HistoryPage />),
          page('/content', { titleKey: 'nav.content', section: 'content' }, <ContentsPage />),
          page('/content/:motionId', { titleKey: 'page.manual', headerKey: 'nav.content', section: 'content', back: '/content' }, <ContentDetailPage />),
          page('/content/:motionId/video', { titleKey: 'page.manual', section: 'content', back: '/content' }, <Navigate to=".." relative="path" replace />),
          page('/practice', { titleKey: 'nav.practice', section: 'practice' }, <PracticePage />),
          page('/practice/record/:motionId', { titleKey: 'page.record', section: 'practice', back: '/practice', hideChatbot: true }, <RecordPage />),
          // TODO(INTEGRATION): 분석 상태 API가 만들어지면 분석 중에는 메뉴 숨김
          page('/practice/feedback/:attemptId', { titleKey: 'page.feedback', section: 'practice', back: '/practice' }, <PreparingPage />),
          page('/search', { titleKey: 'page.search', headerKey: 'page.search', section: 'content', back: '/content' }, <SearchPage />),
          page('/my/inquiries', { titleKey: 'inquiry.title', headerKey: 'page.help', section: 'my', back: '/help' }, <InquiriesPage />),
          page('/settings', { titleKey: 'page.settings', headerKey: 'page.profile', section: 'my', back: '/my' }, <SettingsPage />),
          page('/settings/delete-account', {
            titleKey: 'page.deleteAccount',
            headerKey: 'page.settings',
            section: 'my',
            back: '/settings',
            hideMenu: true,
            beforeConsent: true,
            hideChatbot: true,
          }, <DeleteAccountPage />),
          page('/help', { titleKey: 'page.help', headerKey: 'page.profile', section: 'my', back: '/settings' }, <HelpPage />),
        ],
      },
    ],
  },
]

// TODO(TEMP): 개발용 /dev와 /dev/google. 실제 로그인으로 모든 화면을 확인할 수 있으면 삭제
// 개발할 때만 열리는 확인용 화면입니다. 빌드 결과에는 들어가지 않습니다.
if (import.meta.env.DEV) {
  routes.push({
    path: '/dev',
    lazy: async () => ({ Component: (await import('../pages/dev/DevPage')).default }),
  })
}

// 가짜 Google 화면은 Mock을 쓸 때만 있습니다. 실제 백엔드에 연결하면 열리지 않습니다.
if (useMock) {
  routes.push({
    path: '/dev/google',
    lazy: async () => ({ Component: (await import('../pages/dev/MockGooglePage')).default }),
  })
}

export const router = createBrowserRouter([
  {
    element: <SessionProvider><Outlet /></SessionProvider>,
    errorElement: <RouteErrorPage />,
    hydrateFallbackElement: <></>,
    children: routes,
  },
])
