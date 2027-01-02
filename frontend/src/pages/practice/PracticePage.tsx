import { useTranslation } from 'react-i18next'
import ApparatusTabs from '../../components/ApparatusTabs'
import LoadError from '../../components/LoadError'
import MotionCards, { MotionCardsLoading } from '../../components/MotionCards'
import RingRingScene, { RingRingCard } from '../../components/RingRingScene'
import { MessageView } from '../../components/StatusView'
import { useApparatusMotions } from '../../components/useApparatusMotions'
import styles from './PracticePage.module.css'

export default function PracticePage() {
  const { t } = useTranslation()
  const { motions, selected, items, select } = useApparatusMotions()

  const picture = <RingRingScene motion="contentsError" />

  function renderMotions() {
    if (motions.status === 'loading') return <MotionCardsLoading layout="rows" />
    if (motions.status === 'error') return <LoadError code={motions.code} onRetry={motions.reload} picture={picture} title={t('content.loadError')} />
    if (items.length === 0) return <MessageView kind="empty" picture={picture} title={t('practice.empty')} />
    return <MotionCards motions={items} base="/practice/record" layout="rows" />
  }

  return (
    <div className="narrow">
      <h1 className="visually-hidden">{t('nav.practice')}</h1>
      <RingRingCard motion="practice" tone="soft" size={130}>
        <p className={styles.today}>{t('practice.today')}</p>
      </RingRingCard>
      <ApparatusTabs selected={selected} onSelect={select} />
      <h2 className="visually-hidden">{t('practice.choose')}</h2>
      {renderMotions()}
    </div>
  )
}
