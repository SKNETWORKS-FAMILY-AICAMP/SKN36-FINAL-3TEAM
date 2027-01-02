import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import Button from './Button'
import { MessageView } from './StatusView'
import { getLoadErrorKey } from './useErrorMessage'

type LoadErrorProps = {
  /** 오류 코드. 연결이 끊긴 것과 서버 오류를 구분해서 안내합니다. */
  code: string
  title?: string
  onRetry: () => void
  picture?: ReactNode
  /** 서버 API를 아직 만들지 않은 화면. 없는 주소라는 오류 대신 "준비 중"을 보여 줍니다. */
  preparing?: boolean
}

/** 화면에 필요한 값을 불러오지 못했을 때 */
export default function LoadError({ code, title, onRetry, picture, preparing = false }: LoadErrorProps) {
  const { t } = useTranslation()
  // TODO(TEMP): 콘텐츠 API가 없는 동안의 안내. API를 연결한 화면부터 preparing을 빼고, 모두 빼면 삭제
  if (preparing && code === 'NOT_FOUND') {
    return (
      <MessageView
        kind="empty"
        title={t('status.preparingTitle')}
        description={t('status.preparingDescription')}
      />
    )
  }
  return (
    <MessageView
      kind="error"
      title={title ?? t('status.loadErrorTitle')}
      description={t(getLoadErrorKey(code))}
      picture={picture}
      action={<Button onClick={onRetry}>{t('action.retry')}</Button>}
    />
  )
}
