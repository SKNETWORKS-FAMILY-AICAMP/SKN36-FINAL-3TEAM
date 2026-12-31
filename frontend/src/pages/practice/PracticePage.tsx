import { useTranslation } from 'react-i18next'
import ApparatusTabs from '../../components/ApparatusTabs'
import LoadError from '../../components/LoadError'
import MotionCards from '../../components/MotionCards'
import { LoadingView, MessageView } from '../../components/StatusView'
import { useApparatusMotions } from '../../components/useApparatusMotions'
import styles from './PracticePage.module.css'

export default function PracticePage() {
  const { t } = useTranslation()
  const { motions, selected, items, select } = useApparatusMotions()

  function renderMotions() {
    if (motions.status === 'loading') return <LoadingView />
    if (motions.status === 'error') return <LoadError code={motions.code} onRetry={motions.reload} />
    if (items.length === 0) return <MessageView kind="empty" title={t('practice.empty')} />
    return <MotionCards motions={items} base="/practice/record" action={t('practice.select')} />
  }

  return (
    <>
      <h1>{t('nav.practice')}</h1>
      <ApparatusTabs selected={selected} onSelect={select} />
      <h2 className={styles.heading}>{t('practice.choose')}</h2>
      {renderMotions()}
    </>
  )
}
