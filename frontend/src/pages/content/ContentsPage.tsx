import { useTranslation } from 'react-i18next'
import ApparatusTabs from '../../components/ApparatusTabs'
import LoadError from '../../components/LoadError'
import MotionCards from '../../components/MotionCards'
import Pager from '../../components/Pager'
import { LoadingView, MessageView } from '../../components/StatusView'
import { useApparatusMotions } from '../../components/useApparatusMotions'
import { usePaging } from '../../components/usePaging'

export default function ContentsPage() {
  const { t } = useTranslation()
  const { motions, selected, items, select } = useApparatusMotions()
  const { items: shown, pager } = usePaging(items)

  function renderMotions() {
    if (motions.status === 'loading') return <LoadingView />
    if (motions.status === 'error') return <LoadError code={motions.code} onRetry={motions.reload} />
    if (items.length === 0) return <MessageView kind="empty" title={t('practice.empty')} />
    return (
      <>
        <MotionCards motions={shown} base="/content" action={t('content.view')} showApparatus />
        <Pager {...pager} />
      </>
    )
  }

  return (
    <>
      <h1>{t('nav.content')}</h1>
      <ApparatusTabs selected={selected} onSelect={select} />
      {renderMotions()}
    </>
  )
}
