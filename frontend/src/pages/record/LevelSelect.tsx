import { useTranslation } from 'react-i18next'
import { useHeaderTitle } from '../../app/useFocusMode'
import Button from '../../components/Button'
import PageTitle from '../../components/PageTitle'
import type { Motion } from '../../types/content'
import { levels, type Level } from '../../types/practice'
import CueHint from './CueHint'
import styles from './LevelSelect.module.css'

type LevelSelectProps = {
  motion: Motion
  level: Level
  onChange: (level: Level) => void
  onStart: () => void
}

// TODO(PENDING): 추천 난이도 표시. 추천 기준이 확정되면 추가
export default function LevelSelect({ motion, level, onChange, onStart }: LevelSelectProps) {
  const { t } = useTranslation()
  useHeaderTitle(t('nav.practice'))

  return (
    <div className={styles.page}>
      <PageTitle>{t('record.chooseLevel')}</PageTitle>
      <p className={styles.motion}>{motion.name}, {t('record.whole')}</p>

      <fieldset className={styles.choices}>
        <legend className="visually-hidden">{t('record.chooseLevel')}</legend>
        {levels.map((item, index) => (
          <label key={item} className="card">
            <input
              type="radio"
              name="level"
              value={item}
              checked={item === level}
              onChange={() => onChange(item)}
            />
            <span className={styles.badge} data-level={index + 1} aria-hidden="true">
              <span><i /><i /><i /></span>
              {`Lv.${index + 1}`}
            </span>
            <span>
              <strong>{t(`level.${item}`)}</strong>
              <small>{t(`level.${item}Detail`)}</small>
            </span>
          </label>
        ))}
      </fieldset>

      <div className={styles.guide}>
        <small>{t('record.guide')}</small>
        <CueHint motionId={motion.motionId} level={level} labelHidden />
      </div>

      <Button className={styles.start} onClick={onStart}>{t('record.start')}</Button>
    </div>
  )
}
