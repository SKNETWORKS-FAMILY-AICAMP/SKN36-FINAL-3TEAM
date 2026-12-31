import { useCallback, useState, type SyntheticEvent } from 'react'

/** 영상과 자막을 불러오지 못했는지 확인합니다. */
export function useVideoStatus() {
  const [videoFailed, setVideoFailed] = useState(false)
  const [captionsFailed, setCaptionsFailed] = useState(false)

  // 자막 오류는 React 이벤트로 받을 수 없어 직접 듣습니다.
  const watchCaptions = useCallback((track: HTMLTrackElement | null) => {
    if (!track) return
    const onError = () => setCaptionsFailed(true)
    track.addEventListener('error', onError)
    return () => track.removeEventListener('error', onError)
  }, [])

  function onVideoError(event: SyntheticEvent) {
    if (event.target === event.currentTarget) setVideoFailed(true)
  }

  return { videoFailed, captionsFailed, onVideoError, watchCaptions }
}
