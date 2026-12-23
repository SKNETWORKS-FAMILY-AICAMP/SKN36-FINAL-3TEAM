import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router'
import '../src/styles/global.css'
import i18n from '../src/i18n'
import { setMockFetch, useMock } from '../src/services/api/client'
import { router } from './router'

// 관리자 웹은 한국어만 씁니다. 회원 웹과 같이 쓰는 컴포넌트의 문구도 한국어로 맞춥니다.
await i18n.changeLanguage('ko')
document.documentElement.lang = 'ko'

if (useMock) setMockFetch((await import('./mocks/server')).mockFetch)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
