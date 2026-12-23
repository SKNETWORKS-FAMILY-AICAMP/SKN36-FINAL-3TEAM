import { useTranslation } from 'react-i18next'
import { formatScore } from '../../components/format'
import type { Motion } from '../../types/content'
import type { AttemptSummary } from '../../types/practice'

/** 연습 기록 한 줄에 쓰는 글자. 마이페이지와 연습 기록 화면이 같이 씁니다. */
export function useAttemptText(motions: Motion[] | null) {
  const { t } = useTranslation()

  return (attempt: AttemptSummary) => ({
    name: motions
      ? (motions.find(({ motionId }) => motionId === attempt.motionId)?.name ?? t('history.unknownMotion'))
      : attempt.motionId, // 이름을 받지 못했으면 동작 ID로 구분합니다.
    detail: [t(`level.${attempt.level}`), !attempt.saveOriginal && t('history.feedbackOnly')]
      .filter(Boolean)
      .join(' · '),
    result:
      attempt.status === 'completed' ? formatScore(attempt.overallScore) : t(`history.${attempt.status}`),
  })
}
