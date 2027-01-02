import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { getCueHint } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import type { Level } from '../../types/practice'
import styles from './CueHint.module.css'

/** 초급은 예시 문장, 중급은 키워드, 고급은 힌트 없음. 난이도 선택과 녹음 화면이 같이 씁니다. */
export default function CueHint({ motionId, level, labelHidden = false }: {
  motionId: string
  level: Level
  /** 위에 다른 제목이 있으면 "예시 문장" 같은 이름을 눈에 보이지 않게 둡니다. */
  labelHidden?: boolean
}) {
  const { t } = useTranslation()
  const load = useCallback(() => getCueHint(motionId), [motionId])
  const hint = useLoad(load)

  function renderHint() {
    if (level === 'advanced') return <p className={styles.main}>{t('record.noHint')}</p>
    if (hint.status === 'loading') return <p>{t('status.loading')}</p>
    if (hint.status === 'error' || !hint.data) return <p>{t('record.hintPreparing')}</p>
    if (level === 'beginner') return <p className={styles.main} lang="en">“{hint.data.sentence}”</p>
    return (
      <ul className={styles.keywords} lang="en">
        {hint.data.keywords.map((keyword) => <li key={keyword}>{keyword}</li>)}
      </ul>
    )
  }

  return (
    <div aria-live="polite">
      <small className={labelHidden ? 'visually-hidden' : styles.label}>{t(`level.${level}Hint`)}</small>
      {renderHint()}
    </div>
  )
}
