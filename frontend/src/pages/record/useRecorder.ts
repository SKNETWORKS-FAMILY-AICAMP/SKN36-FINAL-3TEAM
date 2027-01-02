import { useCallback, useEffect, useRef, useState } from 'react'
import { useMock } from '../../services/api/client'
import { MAX_RECORDING_SECONDS } from '../../types/practice'

export type RecorderStatus = 'idle' | 'recording' | 'paused' | 'finished'

/** 녹음 화면이 쓰는 값과 동작. 실제 녹음을 연결해도 이 모양을 지키면 화면은 고치지 않습니다. */
export type Recorder = {
  status: RecorderStatus
  /** 지금까지 녹음한 시간(초). MAX_RECORDING_SECONDS를 넘지 않습니다. */
  seconds: number
  /** 끝낸 녹음. 아직 없거나 녹음할 수 없으면 null */
  audio: Blob | null
  start: () => void
  pause: () => void
  finish: () => void
  /** 녹음을 버리고 처음으로 */
  reset: () => void
}

const MAX_MS = MAX_RECORDING_SECONDS * 1000

/**
 * TODO(INTEGRATION): 지금은 마이크를 켜지 않고 시간만 잽니다. 녹음 기능이 만들어지면 이 파일 안에서 연결.
 * 제출할 형식은 16kHz, 모노, 16비트 WAV입니다. (docs/policies/frontend.md 7장)
 */
export function useRecorder(): Recorder {
  const [status, setStatus] = useState<RecorderStatus>('idle')
  const [elapsed, setElapsed] = useState(0)
  const [audio, setAudio] = useState<Blob | null>(null)
  /** 멈추기 전까지 녹음한 시간 */
  const savedRef = useRef(0)

  useEffect(() => {
    if (status !== 'recording') return
    const startedAt = performance.now() - savedRef.current

    function update() {
      savedRef.current = Math.min(performance.now() - startedAt, MAX_MS)
      setElapsed(savedRef.current)
      if (savedRef.current >= MAX_MS) setStatus('finished')
    }
    // 다른 앱이나 탭으로 가면 일시정지합니다. 돌아와서 이어서 녹음할 수 있습니다.
    function handleVisibility() {
      if (document.hidden) setStatus('paused')
    }
    const timer = setInterval(update, 200)
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      update()
      clearInterval(timer)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [status])

  useEffect(() => {
    if (!import.meta.env.DEV || !useMock || status !== 'finished') return
    let active = true
    // Mock에서는 목소리 대신 시험용 소리로 제출까지 확인합니다.
    void import('../../mocks/practice').then(async ({ createMockAudioUrl }) => {
      const sample = await (await fetch(createMockAudioUrl())).blob()
      if (active) setAudio(sample)
    })
    return () => {
      active = false
    }
  }, [status])

  const reset = useCallback(() => {
    savedRef.current = 0
    setElapsed(0)
    setAudio(null)
    setStatus('idle')
  }, [])

  return {
    status,
    seconds: Math.floor(elapsed / 1000),
    audio,
    start: () => {
      if (status === 'idle') savedRef.current = 0
      setStatus('recording')
    },
    pause: () => setStatus('paused'),
    finish: () => setStatus('finished'),
    reset,
  }
}
