import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../components/Button'
import RingRingScene from '../components/RingRingScene'
import { MessageView } from '../components/StatusView'

export default function NotFoundPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()

  return (
    <MessageView
      kind="empty"
      picture={<RingRingScene motion="noResult" />}
      heading="h1"
      title={t('page.notFound')}
      description={t('status.notFoundDescription')}
      action={<Button onClick={() => void navigate('/')}>{t('action.goToStart')}</Button>}
    />
  )
}
