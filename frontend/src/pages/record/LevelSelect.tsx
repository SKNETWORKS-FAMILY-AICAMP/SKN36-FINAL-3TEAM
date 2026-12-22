import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import { motionPicture } from '../../components/motionPicture'
import type { Motion } from '../../types/content'
import { levels, type Level } from '../../types/practice'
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

  return (
    <div className={styles.columns}>
      <div>
        <img className={styles.picture} src={motionPicture[motion.apparatus]} alt="" />
        <h2>{motion.name}</h2>
        <p className={styles.description}>{t(`apparatus.${motion.apparatus}`)} · {t('record.whole')}</p>
      </div>

      <div className={styles.choices}>
        <fieldset>
          <legend>{t('record.chooseLevel')}</legend>
          {levels.map((item) => (
            <label key={item}>
              <input
                type="radio"
                name="level"
                value={item}
                checked={item === level}
                onChange={() => onChange(item)}
              />
              <span>
                <strong>{t(`level.${item}`)}</strong>
                <small>{t(`level.${item}Hint`)}</small>
              </span>
            </label>
          ))}
        </fieldset>

        {/* TODO(INTEGRATION): 콘텐츠 API가 만들어지면 난이도에 맞는 승인된 예시 문장과 키워드 표시 */}
        <div className={styles.guide} aria-live="polite">
          <strong>{t('record.guide')}</strong>
          <p>{t(`record.${level}Guide`)}</p>
        </div>

        <Button className={styles.start} onClick={onStart}>{t('record.start')}</Button>
      </div>
    </div>
  )
}
