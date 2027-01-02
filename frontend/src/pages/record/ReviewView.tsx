import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useHeaderTitle } from '../../app/useFocusMode'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import RingRingScene from '../../components/RingRingScene'
import { useErrorMessage } from '../../components/useErrorMessage'
import { onStopSound } from '../../session/stopSound'
import type { Motion } from '../../types/content'
import { MAX_RECORDING_SECONDS } from '../../types/practice'
import { formatSeconds } from './formatSeconds'
import PreviewNotice from './PreviewNotice'
import styles from './ReviewView.module.css'
import type { Recorder } from './useRecorder'
import type { Submission } from './useSubmitAttempt'

/** 서버가 녹음 파일을 거절한 이유. 다시 보내도 같아서 새로 녹음해야 합니다. */
const rejectedCodes = ['FILE_TOO_LARGE', 'AUDIO_TOO_LONG', 'INVALID_AUDIO'] as const

const bars = Array.from({ length: 28 }, (_, index) => 8 + index)

type ReviewViewProps = { motion: Motion; recorder: Recorder; submission: Submission; onRecordAgain: () => void }

/** 보내기 전에 들어 보고, 녹음을 보관할지 고릅니다. */
export default function ReviewView({ motion, recorder, submission, onRecordAgain }: ReviewViewProps) {
  const { t } = useTranslation()
  const toMessage = useErrorMessage()
  const { audio, seconds } = recorder
  const { isSending, errorCode, lockedChoice, submit } = submission
  const headingRef = useRef<HTMLHeadingElement>(null)
  const { isPlaying, toggle, stop } = usePreview(audio)
  const rejected = rejectedCodes.find((code) => code === errorCode)
  const canSubmit = audio !== null && !rejected

  useHeaderTitle(motion.name)
  useEffect(() => headingRef.current?.focus(), [])

  function send(saveOriginal: boolean) {
    if (!audio) return
    stop()
    void submit(audio, saveOriginal)
  }

  return (
    <div className={styles.review}>
      <h1 ref={headingRef} tabIndex={-1}>{t('record.reviewTitle')}</h1>
      <PreviewNotice about="recorder" />
      {seconds >= MAX_RECORDING_SECONDS && <Notice>{t('record.timeUp', { seconds: MAX_RECORDING_SECONDS })}</Notice>}

      <div className={styles.scene}>
        <RingRingScene motion="review" size={180} bubble={t('record.reviewBubble')} pinkBubble />
      </div>

      <div className={`${styles.player} card`}>
        <button
          type="button"
          className={styles.play}
          aria-label={t(isPlaying ? 'record.stopPreview' : 'record.playPreview')}
          disabled={!audio}
          onClick={toggle}
        >
          <Icon name={isPlaying ? 'stop' : 'play'} />
        </button>
        <span className={styles.bars} data-playing={isPlaying} aria-hidden="true">
          {bars.map((height) => <i key={height} style={{ height }} />)}
        </span>
        <strong>{formatSeconds(seconds)}</strong>
        <button type="button" className={styles.again} disabled={isSending} onClick={onRecordAgain}>
          {t('record.recordAgain')}
        </button>
      </div>

      {errorCode && !isSending && (
        <Notice kind="alert">{rejected ? t(`record.${rejected}`) : toMessage(errorCode)}</Notice>
      )}
      {lockedChoice !== null && !isSending && <Notice>{t('record.sameChoice')}</Notice>}
      <div className={styles.choices}>
        <Button disabled={!canSubmit || isSending || lockedChoice === false} aria-describedby="save-hint" onClick={() => send(true)}>
          {t('record.saveAndFeedback')}
        </Button>
        <p id="save-hint">{t('record.saveHint')}</p>
        <Button
          variant="secondary"
          disabled={!canSubmit || isSending || lockedChoice === true}
          aria-describedby="only-hint"
          onClick={() => send(false)}
        >
          {t('record.feedbackOnly')}
        </Button>
        <p id="only-hint">{t('record.feedbackOnlyHint')}</p>
        {isSending && <p role="status">{t('record.sending')}</p>}
      </div>
    </div>
  )
}

/** 아직 보내지 않은 녹음을 이 기기에서만 재생합니다. */
function usePreview(audio: Blob | null) {
  const [isPlaying, setIsPlaying] = useState(false)
  const playerRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    if (!audio) return
    const url = URL.createObjectURL(audio)
    const player = new Audio(url)
    player.onended = player.onerror = () => setIsPlaying(false)
    playerRef.current = player
    return () => {
      player.pause()
      playerRef.current = null
      URL.revokeObjectURL(url)
    }
  }, [audio])

  function stop() {
    playerRef.current?.pause()
    setIsPlaying(false)
  }
  // 로그아웃하면 재생을 바로 멈춥니다.
  useEffect(() => onStopSound(() => {
    playerRef.current?.pause()
    setIsPlaying(false)
  }), [])

  function toggle() {
    const player = playerRef.current
    if (!player) return
    if (isPlaying) {
      stop()
      return
    }
    player.currentTime = 0
    setIsPlaying(true)
    player.play().catch(() => setIsPlaying(false))
  }

  return { isPlaying, toggle, stop }
}
