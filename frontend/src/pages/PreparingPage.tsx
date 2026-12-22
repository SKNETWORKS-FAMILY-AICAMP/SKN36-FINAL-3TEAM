import { useTranslation } from 'react-i18next'
import { useRouteInfo } from '../app/useRouteInfo'
import PageTitle from '../components/PageTitle'
import { MessageView } from '../components/StatusView'

/** 아직 만들지 않은 화면에 임시로 보여 줍니다. */
export default function PreparingPage() {
  const { t } = useTranslation()
  const info = useRouteInfo()

  return (
    <>
      {info && <PageTitle>{t(info.titleKey)}</PageTitle>}
      <MessageView
        kind="empty"
        title={t('status.preparingTitle')}
        description={t('status.preparingDescription')}
      />
    </>
  )
}
