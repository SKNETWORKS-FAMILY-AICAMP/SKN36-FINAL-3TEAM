import { useNavigate } from 'react-router'
import Button from '../../src/components/Button'
import { MessageView } from '../../src/components/StatusView'
import { useTitle } from '../layout/useTitle'

export default function NotFoundPage() {
  const navigate = useNavigate()
  useTitle('페이지 없음')
  return (
    <MessageView
      kind="empty"
      title="페이지를 찾을 수 없어요"
      action={<Button onClick={() => void navigate('/members')}>회원 목록으로</Button>}
    />
  )
}
