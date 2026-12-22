import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { MessageView } from '../components/StatusView'

export default function NotFoundPage() {
  const { t } = useTranslation()

  return (
    <MessageView
      kind="empty"
      title={t('page.notFound')}
      description={t('status.notFoundDescription')}
      action={<Link to="/">{t('action.goToStart')}</Link>}
    />
  )
}
