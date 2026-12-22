import { createBrowserRouter, Outlet, type RouteObject } from 'react-router'
import NotFoundPage from '../pages/NotFoundPage'
import PreparingPage from '../pages/PreparingPage'
import RouteErrorPage from '../pages/RouteErrorPage'
import SearchPage from '../pages/SearchPage'
import StartPage from '../pages/StartPage'
import MemberLayout from './MemberLayout'
import PublicLayout from './PublicLayout'
import type { RouteInfo } from './useRouteInfo'

function page(path: string, info: RouteInfo, element = <PreparingPage />): RouteObject {
  return { path, element, handle: info }
}

// 화면을 만들면 PreparingPage 대신 그 화면을 넣습니다.
// 로그인 확인은 아직 없습니다. 회원 인증 화면을 만들 때 추가합니다.
const routes: RouteObject[] = [
  {
    element: <PublicLayout />,
    children: [
      page('/', { titleKey: 'page.start' }, <StartPage />),
      page('/login', { titleKey: 'page.login' }),
      page('/signup/terms', { titleKey: 'page.terms' }),
      page('/account/deletion-pending', { titleKey: 'page.deletionPending' }),
      page('*', { titleKey: 'page.notFound' }, <NotFoundPage />),
    ],
  },
  {
    element: <MemberLayout />,
    children: [
      page('/my', { titleKey: 'nav.my', section: 'my' }),
      page('/my/history', { titleKey: 'page.history', section: 'my', back: true }),
      page('/content', { titleKey: 'nav.content', section: 'content' }),
      page('/content/:motionId', { titleKey: 'page.manual', section: 'content', back: true }),
      page('/content/:motionId/video', { titleKey: 'page.video', section: 'content', back: true }),
      page('/practice', { titleKey: 'nav.practice', section: 'practice' }),
      page('/practice/record/:motionId', { titleKey: 'page.record', section: 'practice', back: true, hideChatbot: true }),
      page('/practice/feedback/:attemptId', { titleKey: 'page.feedback', section: 'practice', back: true }),
      page('/search', { titleKey: 'page.search', section: 'content', back: true }, <SearchPage />),
      page('/settings', { titleKey: 'page.settings', section: 'my', back: true }),
      page('/settings/delete-account', {
        titleKey: 'page.deleteAccount',
        section: 'my',
        back: true,
        hideMenu: true,
        hideChatbot: true,
      }),
      page('/help', { titleKey: 'page.help', section: 'my', back: true }),
    ],
  },
]

// 개발할 때만 열리는 확인용 화면입니다. 빌드 결과에는 들어가지 않습니다.
if (import.meta.env.DEV) {
  routes.push({
    path: '/dev',
    lazy: async () => ({ Component: (await import('../pages/DevPage')).default }),
  })
}

export const router = createBrowserRouter([
  {
    element: <Outlet />,
    errorElement: <RouteErrorPage />,
    hydrateFallbackElement: <></>,
    children: routes,
  },
])
