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
      heading="h1"
      title="페이지를 찾을 수 없어요"
      description="주소를 확인하거나 첫 화면으로 돌아가 주세요."
      action={<Button onClick={() => void navigate('/dashboard')}>첫 화면으로</Button>}
    />
  )
}
