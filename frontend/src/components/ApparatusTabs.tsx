import { useTranslation } from 'react-i18next'
import { apparatuses, type Apparatus } from '../types/content'
import styles from './ApparatusTabs.module.css'

type ApparatusTabsProps = { selected?: Apparatus; onSelect: (apparatus: Apparatus) => void }

/** 매트·리포머 선택 */
export default function ApparatusTabs({ selected, onSelect }: ApparatusTabsProps) {
  const { t } = useTranslation()
  return (
    <div className={styles.tabs}>
      {apparatuses.map((apparatus) => (
        <button key={apparatus} type="button" aria-pressed={apparatus === selected} onClick={() => onSelect(apparatus)}>
          {t(`apparatus.${apparatus}`)}
        </button>
      ))}
    </div>
  )
}
