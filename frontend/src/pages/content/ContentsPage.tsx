import { useTranslation } from 'react-i18next'
import ApparatusTabs from '../../components/ApparatusTabs'
import LoadError from '../../components/LoadError'
import MotionCards, { MotionCardsLoading } from '../../components/MotionCards'
import Pager from '../../components/Pager'
import RingRingScene from '../../components/RingRingScene'
import { MessageView } from '../../components/StatusView'
import { useApparatusMotions } from '../../components/useApparatusMotions'
import { usePaging } from '../../components/usePaging'
import styles from './ContentPage.module.css'

export default function ContentsPage() {
  const { t } = useTranslation()
  const { motions, selected, items, select } = useApparatusMotions()
  const { items: shown, pager } = usePaging(items)

  const picture = <RingRingScene motion="contentsError" />

  function renderMotions() {
    if (motions.status === 'loading') return <MotionCardsLoading layout="cards" />
    if (motions.status === 'error') return <LoadError code={motions.code} onRetry={motions.reload} picture={picture} title={t('content.loadError')} />
    if (items.length === 0) return <MessageView kind="empty" picture={picture} title={t('practice.empty')} />
    return (
      <>
        <MotionCards motions={shown} base="/content" layout="cards" />
        <Pager {...pager} />
        <div className={styles.tablet}><RingRingScene motion="contentsTablet" size={120} /></div>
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
