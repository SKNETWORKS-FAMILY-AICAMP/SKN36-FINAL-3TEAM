import type { ParseKeys } from 'i18next'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useMatches } from 'react-router'

/** router.tsx에서 화면마다 적는 정보 */
export type RouteInfo = {
  titleKey: ParseKeys
  /** 켜 둘 메뉴 */
  section?: 'my' | 'content' | 'practice'
  /** 상위 화면 주소. 적으면 상단에 뒤로 가기를 표시 */
  back?: string
  /** 뒤로 가기 옆에 쓰는 이름 (화면 시안 기준). 동작 이름처럼 바뀌는 글은 useHeaderTitle로 정합니다. */
  headerKey?: ParseKeys
  /** 하단 탭·사이드 메뉴·상단 검색과 프로필을 숨김 */
  hideMenu?: boolean
  /** 챗봇 버튼을 숨김. 대화 내용은 남아 있음 */
  hideChatbot?: boolean
  /** 약관에 동의하기 전에도 열 수 있음 */
  beforeConsent?: boolean
}

export function useRouteInfo(): RouteInfo | undefined {
  return useMatches().at(-1)?.handle as RouteInfo | undefined
}

/** 브라우저 탭 제목을 지금 화면 이름으로 바꿉니다. */
export function useDocumentTitle() {
  const { t } = useTranslation()
  const info = useRouteInfo()
  const title = info ? t(info.titleKey) : ''

  useEffect(() => {
    document.title =
      title && title !== 'United Pilates AI' ? `${title} | United Pilates AI` : 'United Pilates AI'
  }, [title])
}
