import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../components/Button'
import { MessageView } from '../components/StatusView'
import { useSession } from '../session/context'

// TODO(INTEGRATION): 로그아웃만 있음. 탈퇴 API가 만들어지면 삭제 예정 날짜와 탈퇴 취소 추가
export default function DeletionPendingPage() {
  const { t } = useTranslation()
  const { signOut } = useSession()
  const [failed, setFailed] = useState(false)

  return (
    <MessageView
      kind="empty"
      title={t('page.deletionPending')}
      description={failed ? t('error.SERVER_ERROR') : t('deletion.description')}
      action={<Button onClick={() => void signOut().catch(() => setFailed(true))}>{t('action.signOut')}</Button>}
    />
  )
}
