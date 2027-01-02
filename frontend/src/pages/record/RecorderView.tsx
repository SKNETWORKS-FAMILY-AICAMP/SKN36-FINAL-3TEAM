import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import type { Motion } from '../../types/content'
import { MAX_RECORDING_SECONDS, type Level } from '../../types/practice'
import CueHint from './CueHint'
import { formatSeconds } from './formatSeconds'
import PreviewNotice from './PreviewNotice'
import styles from './RecorderView.module.css'
import type { Recorder } from './useRecorder'

/** 물결 모양은 꾸밈입니다. 실제 소리 크기가 아닙니다. */
const bars = [5, 6, 6, 5, 6, 5, 20, 26, 32, 28, 24, 18, 5, 4, 6, 15, 20, 24, 22, 20, 18, 14, 12, 4, 10, 14, 18, 16, 17, 15]

type RecorderViewProps = { motion: Motion; level: Level; recorder: Recorder }

/** 녹음 시작 전, 녹음 중, 일시정지 */
export default function RecorderView({ motion, level, recorder }: RecorderViewProps) {
  const { t } = useTranslation()
  const [isDiscarding, setIsDiscarding] = useState(false)
  const { status, seconds, start, pause, finish, reset } = recorder
  const isRecording = status === 'recording'
  const isIdle = status === 'idle'
  const mainLabel = t(isRecording ? 'record.pause' : isIdle ? 'record.begin' : 'record.resume')

  return (
    <div className={`${styles.recorder} actual-size`} data-status={status}>
      <div>
        <h1>{motion.name}</h1>
        <p className={styles.motion}>{t(`apparatus.${motion.apparatus}`)}, {t(`level.${level}`)}</p>
      </div>
      <PreviewNotice about="recorder" />
      <div className="card"><CueHint motionId={motion.motionId} level={level} /></div>

      <div className={styles.meter}>
        <div className={styles.timer} role="timer" aria-label={t('record.time')}>{formatSeconds(seconds)}</div>
        <p role="status">
          {t(isRecording ? 'record.recordingStatus' : isIdle ? 'record.readyStatus' : 'record.pausedStatus', { seconds: MAX_RECORDING_SECONDS })}
        </p>
        <div className={styles.wave} aria-hidden="true">
          {bars.map((height, index) => <i key={index} style={{ height, animationDelay: `${(index % 7) * -0.13}s` }} />)}
        </div>
      </div>

      {isDiscarding && (
        <div className={`${styles.discard} card`} role="alert">
          <strong>{t('record.discardQuestion')}</strong>
          <div>
            <Button variant="secondary" onClick={() => setIsDiscarding(false)}>{t('record.keep')}</Button>
            <Button
              variant="danger"
              onClick={() => {
                setIsDiscarding(false)
                reset()
              }}
            >
              {t('record.discard')}
            </Button>
          </div>
        </div>
      )}

      <div className={styles.dock}>
        <button
          type="button"
          className={styles.side}
          disabled={isIdle}
          onClick={() => {
            pause()
            setIsDiscarding(true)
          }}
        >
          <span><Icon name="close" /></span>
          {t('record.discard')}
        </button>
        <button
          type="button"
          className={styles.record}
          onClick={() => {
            setIsDiscarding(false)
            if (isRecording) pause()
            else start()
          }}
        >
          <span><Icon name={isRecording ? 'pause' : 'mic'} size={40} /></span>
          {mainLabel}
        </button>
        <button type="button" className={styles.side} disabled={seconds === 0} onClick={finish}>
          <span><Icon name="check" /></span>
          {t('record.finish')}
        </button>
      </div>
    </div>
  )
}
