import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { useFocusMode } from '../../app/useFocusMode'
import { useLeaveGuard } from '../../components/useLeaveGuard'
import type { Motion } from '../../types/content'
import type { Level } from '../../types/practice'
import { feedbackOpen, getFeedbackPath } from '../feedback/path'
import RecorderView from './RecorderView'
import ReviewView from './ReviewView'
import { useRecorder } from './useRecorder'
import { useSubmitAttempt } from './useSubmitAttempt'

/** 녹음 → 확인 → 제출. 제출하면 분석 화면으로 갑니다. */
export default function RecordingStep({ motion, level }: { motion: Motion; level: Level }) {
  const navigate = useNavigate()
  const recorder = useRecorder()
  const [attemptId, setAttemptId] = useState<string | null>(null)
  const submission = useSubmitAttempt({ motionId: motion.motionId, level, onAccepted: setAttemptId })
  const { dialog } = useLeaveGuard(recorder.status !== 'idle' && !attemptId, submission.isSending, 'recording')
  useFocusMode()

  // 나가기 확인을 끈 다음에 옮겨야 해서, 누른 자리에서 바로 옮기지 않습니다.
  useEffect(() => {
    if (attemptId) void navigate(feedbackOpen ? getFeedbackPath(attemptId) : '/my/history', { replace: true })
  }, [attemptId, navigate])

  function startOver() {
    submission.reset()
    recorder.reset()
  }

  return (
    <>
      {recorder.status === 'finished'
        ? <ReviewView motion={motion} recorder={recorder} submission={submission} onRecordAgain={startOver} />
        : <RecorderView motion={motion} level={level} recorder={recorder} />}
      {dialog}
    </>
  )
}
