import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import Notice from '../../components/Notice'
import { RingRingScore } from '../../components/RingRing/RingRing'
import ScoreRing from '../../components/ScoreRing'
import { useSession } from '../../session/context'
import { criterionKeys, type AttemptDetail } from '../../types/practice'
import PlayButton from '../my/PlayButton'
import { useRecordingPlayer } from '../my/useRecordingPlayer'
import PreviewNotice from '../record/PreviewNotice'
import styles from './ResultView.module.css'

type ResultViewProps = { attempt: AttemptDetail; name: string; onRecordAgain: () => void }

/** RingRingScore의 동작이 바뀌는 점수와 같습니다. */
function getPraiseKey(score: number) {
  if (score >= 85) return 'feedback.high'
  return score >= 60 ? 'feedback.mid' : 'feedback.low'
}

/** AI 평가 결과. 종합 점수는 계산하지 않고 서버가 보낸 값을 그대로 보여 줍니다. */
export default function ResultView({ attempt, name, onRecordAgain }: ResultViewProps) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { state } = useSession()
  const { attemptId, motionId, overallScore, criteria = [], correction, canPlay } = attempt
  const member = state.status === 'member' ? state.info.user?.displayName : undefined

  return (
    <>
      <PreviewNotice about="evaluation" />
      <div className={styles.result}>
        <div className={styles.column}>
          {overallScore !== undefined && (
            <section className={styles.score}>
              <RingRingScore score={overallScore} size={270}>
                <strong>{overallScore}%</strong>
                <small>{t('feedback.aiScore')}</small>
              </RingRingScore>
              <h2>{t(getPraiseKey(overallScore), { name: member })}</h2>
            </section>
          )}

          {(canPlay || correction) && (
            <section className={`${styles.cue} card`}>
              {/* TODO(INTEGRATION): 응답에 전사문이 들어오면 말한 문장을 함께 표시 */}
              {canPlay && <MyRecording attemptId={attemptId} name={name} />}
              {/* TODO(INTEGRATION): 문장 듣기(TTS)가 생기면 듣기 버튼 추가 */}
              {correction && (
                <div className={styles.correction}>
                  <small>{t('feedback.trySaying')}</small>
                  <p lang="en" className="user-text">“{correction}”</p>
                </div>
              )}
            </section>
          )}

        </div>
        <div className={styles.column}>
          <ul className={`${styles.criteria} card`}>
            {criteria.map(({ key, score, reason }) => {
              const known = criterionKeys.find((item) => item === key)
              return (
                <li key={key}>
                  <ScoreRing score={score} />
                  <div>
                    <strong>{known ? t(`criterion.${known}`) : key}</strong>
                    <p className="user-text">{reason}</p>
                  </div>
                </li>
              )
            })}
          </ul>

          <div className={styles.actions}>
            <Button variant="secondary" onClick={() => void navigate(`/content/${encodeURIComponent(motionId)}`)}>
              {t('feedback.related')}
            </Button>
            <Button className={styles.again} onClick={onRecordAgain}>{t('feedback.practiseAgain')}</Button>
            <Button variant="secondary" onClick={() => void navigate('/practice')}>{t('feedback.other')}</Button>
          </div>
        </div>
      </div>
    </>
  )
}

function MyRecording({ attemptId, name }: { attemptId: string; name: string }) {
  const { t } = useTranslation()
  const [hasFailed, setHasFailed] = useState(false)
  const { player, play, stop } = useRecordingPlayer(() => setHasFailed(true))

  return (
    <div>
      <div className={styles.recording}>
        <PlayButton
          name={name}
          active={player !== null}
          loading={player?.loading ?? false}
          onPlay={() => {
            setHasFailed(false)
            void play(attemptId)
          }}
          onStop={stop}
        />
        <strong>{t('feedback.myRecording')}</strong>
      </div>
      {hasFailed && <Notice kind="alert">{t('history.playError')}</Notice>}
    </div>
  )
}
