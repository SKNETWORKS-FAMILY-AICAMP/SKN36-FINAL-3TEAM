import { useTranslation } from 'react-i18next'
import { useRouteInfo } from '../app/useRouteInfo'
import PageTitle from '../components/PageTitle'
import RingRingScene from '../components/RingRingScene'
import { MessageView } from '../components/StatusView'

// TODO(TEMP): 만들지 않은 화면의 자리 표시. router.tsx에서 쓰는 곳이 없어지면 삭제
export default function PreparingPage() {
  const { t } = useTranslation()
  const info = useRouteInfo()

  return (
    <>
      {info && <PageTitle>{t(info.titleKey)}</PageTitle>}
      <MessageView
        kind="empty"
        picture={<RingRingScene />}
        title={t('status.preparingTitle')}
        description={t('status.preparingDescription')}
      />
    </>
  )
}
