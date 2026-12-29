import { useCallback, useEffect, useRef, useState } from 'react'
import { getRecordingUrl } from '../../services/api/practice'
import { onStopSound } from '../../session/stopSound'

type Player = {
  attemptId: string
  /** 재생 주소를 받는 중 */
  loading: boolean
}

/**
 * 연습 기록의 녹음을 재생합니다. audio를 하나만 써서 두 녹음이 겹치지 않습니다.
 * 주소를 받는 사이에 다른 녹음을 누르거나 멈추면 먼저 누른 것은 재생하지 않습니다.
 * 멈출 때마다 받은 소리를 비웁니다. 다시 누르면 서버가 로그인과 동의를 다시 확인합니다.
 */
export function useRecordingPlayer(onError: (attemptId: string) => void) {
  const [player, setPlayer] = useState<Player | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const lastRequest = useRef(0)

  const stop = useCallback(() => {
    lastRequest.current += 1
    const audio = audioRef.current
    if (audio) {
      audio.onended = audio.onerror = null
      audio.pause()
      // 주소를 떼고 load()를 불러야 브라우저가 받아 둔 소리를 놓습니다.
      audio.removeAttribute('src')
      audio.load()
    }
    setPlayer(null)
  }, [])

  // 화면을 떠나거나, 로그아웃이나 동의 철회를 하면 멈춥니다.
  useEffect(() => stop, [stop])
  useEffect(() => onStopSound(stop), [stop])

  async function play(attemptId: string) {
    stop()
    const request = lastRequest.current
    setPlayer({ attemptId, loading: true })
    // 재생을 시작하지 못했거나 재생하는 도중에 끊겼을 때
    function fail() {
      if (request !== lastRequest.current) return
      stop()
      onError(attemptId)
    }
    try {
      const { url } = await getRecordingUrl(attemptId)
      if (request !== lastRequest.current) return
      audioRef.current ??= new Audio()
      const audio = audioRef.current
      audio.onended = stop
      audio.onerror = fail
      audio.src = url
      await audio.play()
      if (request === lastRequest.current) setPlayer({ attemptId, loading: false })
    } catch {
      fail()
    }
  }

  return { player, play, stop }
}
