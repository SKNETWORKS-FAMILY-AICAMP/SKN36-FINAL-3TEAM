import { useNavigate } from 'react-router'
import Button from '../../src/components/Button'
import LoadError from '../../src/components/LoadError'
import { LoadingView, MessageView } from '../../src/components/StatusView'
import type { Detail } from './useDetail'

type DetailStateProps = {
  detail: Exclude<Detail<unknown>, { status: 'ready' }>
  listPath: string
  name: string
}

/** 상세를 아직 보여 줄 수 없을 때: 불러오는 중, 오류, 없는 번호 */
export default function DetailState({ detail, listPath, name }: DetailStateProps) {
  const navigate = useNavigate()
  if (detail.status === 'loading') return <LoadingView />
  if (detail.status === 'error') return <LoadError code={detail.code} onRetry={detail.reload} />
  return (
    <MessageView
      kind="empty"
      heading="h1"
      title={`${name} 정보를 찾을 수 없어요`}
      action={<Button onClick={() => void navigate(listPath)}>목록으로</Button>}
    />
  )
}
