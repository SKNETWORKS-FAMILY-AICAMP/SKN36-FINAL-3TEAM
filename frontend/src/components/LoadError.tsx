import { useTranslation } from 'react-i18next'
import Button from './Button'
import { MessageView } from './StatusView'
import { getLoadErrorKey } from './useErrorMessage'

type LoadErrorProps = {
  /** 오류 코드. 연결이 끊긴 것과 서버 오류를 구분해서 안내합니다. */
  code: string
  title?: string
  onRetry: () => void
}

/** 화면에 필요한 값을 불러오지 못했을 때 */
export default function LoadError({ code, title, onRetry }: LoadErrorProps) {
  const { t } = useTranslation()
  return (
    <MessageView
      kind="error"
      title={title ?? t('status.loadErrorTitle')}
      description={t(getLoadErrorKey(code))}
      action={<Button onClick={onRetry}>{t('action.retry')}</Button>}
    />
  )
}
