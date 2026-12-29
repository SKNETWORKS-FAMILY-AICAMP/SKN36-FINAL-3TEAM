import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Button from '../../components/Button'
import Checkbox from '../../components/Checkbox'
import { createMockAudioUrl } from '../../mocks/practice'
import { ApiError, getErrorCode, useMock } from '../../services/api/client'
import { getAttempt, retryAttempt, submitAttempt } from '../../services/api/practice'
import { criterionKeys, levels, MAX_RECORDING_SECONDS, type AttemptDetail, type AttemptStatus, type Level, type NewAttempt } from '../../types/practice'
import styles from './DevPage.module.css'

const TEST_MOTION = 'reformer-001'

const statusTexts: Record<AttemptStatus, string> = {
  queued: '대기 중',
  processing: '분석 중. 잠시 뒤 결과 새로고침을 누릅니다.',
  completed: '완료',
  deferred: '판정 보류. 점수 없이 끝났고, 첫 버전은 새로 녹음합니다.',
  failed: '분석 실패',
}
// Mock은 난이도에 따라 정해진 결과로 끝냅니다. (mocks/practice.ts)
const mockResults: Record<Level, string> = { beginner: '완료', intermediate: '판정 보류', advanced: '분석 실패' }
const commandResults = { completed: '완료', deferred: '판정 보류', failed: '분석 실패' }

/** 같은 요청 번호로 다시 보냈지만 처음 녹음이 지워져 같은지 알 수 없는 경우 (api.md 5장) */
function isRecordingUnavailable(error: unknown) {
  const details = error instanceof ApiError ? (error.details as { reason?: unknown } | null) : null
  return details?.reason === 'recording_unavailable'
}

// TODO(TEMP): 녹음 화면과 피드백 화면이 API에 연결되면 삭제
/** 개발용: 녹음을 제출하고 결과를 봅니다. 서버도 로컬 테스트 DB의 테스트 회원만 받습니다. */
export default function AttemptPanel() {
  const { t } = useTranslation()
  const fileInput = useRef<HTMLInputElement>(null)
  const [level, setLevel] = useState<Level>('beginner')
  const [saveOriginal, setSaveOriginal] = useState(true)
  const [submitted, setSubmitted] = useState<NewAttempt | null>(null)
  const [attempt, setAttempt] = useState<AttemptDetail | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function run(name: string, job: () => Promise<AttemptDetail>) {
    setBusy(true)
    try {
      setAttempt(await job())
      setMessage(`${name}: 성공`)
    } catch (error) {
      setMessage(`${name}: ${getErrorCode(error)}${isRecordingUnavailable(error) ? '. 처음 녹음이 없어 비교할 수 없습니다. 결과 새로고침으로 기존 기록을 확인하세요.' : ''}`)
    } finally {
      setBusy(false)
    }
  }

  async function submit(values: NewAttempt) {
    const { attemptId } = await submitAttempt(values)
    setSubmitted(values)
    return getAttempt(attemptId)
  }

  async function submitNew() {
    const audio = fileInput.current?.files?.[0] ?? (await (await fetch(createMockAudioUrl())).blob())
    const requestKey = crypto.randomUUID()
    return submit({ audio, motionId: TEST_MOTION, level, saveOriginal, requestKey })
  }

  /** 길이와 크기는 같고 소리만 조금 다른 녹음. 서버가 409(INVALID_STATE)로 거절해야 합니다. */
  async function submitOtherAudio(values: NewAttempt) {
    const bytes = new Uint8Array(await values.audio.arrayBuffer())
    bytes[bytes.length - 1] ^= 1
    return submit({ ...values, audio: new Blob([bytes], { type: 'audio/wav' }) })
  }

  return (
    <>
      <p>
        {useMock ? '지금은 Mock입니다. 난이도를 골라 제출하면 3초 뒤에 그 결과가 나옵니다. 실패한 연습을 다시 분석하면 완료됩니다. 파일의 형식은 확인하지 않습니다.' : (
          <><code>UP-TEST-001</code>이나 <code>UP-TEST-002</code>만 됩니다. 16kHz, 모노, 16비트 WAV만 받습니다.</>
        )}{' '}
        녹음은 {MAX_RECORDING_SECONDS}초까지 받습니다.{' '}
        로그인하고 녹음에 동의한 뒤에 씁니다. 파일을 고르지 않으면 1초짜리 시험 소리를 보냅니다.
      </p>
      <input ref={fileInput} type="file" accept=".wav,audio/wav" aria-label="녹음 파일" />
      <label>
        난이도{' '}
        <select value={level} onChange={(event) => setLevel(event.target.value as Level)}>
          {levels.map((item) => (
            <option key={item} value={item}>{t(`level.${item}`)}{useMock && ` → ${mockResults[item]}`}</option>
          ))}
        </select>
      </label>
      <Checkbox
        label="원본 저장 (Save & get feedback)"
        checked={saveOriginal}
        onChange={(event) => setSaveOriginal(event.target.checked)}
      />
      <div className={styles.row}>
        <Button disabled={busy} onClick={() => void run('제출', submitNew)}>제출</Button>
        {submitted && (
          <>
            <Button variant="secondary" disabled={busy} onClick={() => void run('같은 제출', () => submit(submitted))}>
              같은 제출 다시 보내기
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => void run('같은 번호, 다른 녹음', () => submitOtherAudio(submitted))}
            >
              같은 번호로 다른 녹음 보내기
            </Button>
          </>
        )}
        {attempt && (
          <Button variant="secondary" disabled={busy} onClick={() => void run('조회', () => getAttempt(attempt.attemptId))}>
            결과 새로고침
          </Button>
        )}
        {attempt?.canRetry && (
          <Button
            variant="secondary"
            disabled={busy}
            onClick={() => void run('다시 분석', async () => {
              await retryAttempt(attempt.attemptId, attempt.runNo)
              return getAttempt(attempt.attemptId)
            })}
          >
            다시 분석
          </Button>
        )}
      </div>
      <p role="status">{message}</p>
      {attempt && <p><strong>{attempt.runNo}번째 실행: {statusTexts[attempt.status]}</strong></p>}
      {!useMock && attempt?.status === 'queued' && (
        <>
          <p>프로젝트 폴더에서 아래 명령 중 하나를 실행하고 <strong>결과 새로고침</strong>을 누릅니다. 위에서부터 {Object.values(commandResults).join(', ')}입니다.</p>
          <pre className={styles.code}>
            {Object.keys(commandResults)
              .map((result) => `uv run python backend/manage.py run_test_evaluation ${attempt.attemptId} --run-no ${attempt.runNo} --result ${result}`)
              .join('\n')}
          </pre>
        </>
      )}
      {attempt?.criteria && (
        <ul>
          {attempt.criteria.map(({ key, score }) => {
            const known = criterionKeys.find((item) => item === key)
            return <li key={key}>{known ? t(`criterion.${known}`) : key}: {score}%</li>
          })}
        </ul>
      )}
      {attempt && <pre className={styles.code}>{JSON.stringify(attempt, null, 2)}</pre>}
      <Link to="/my/history">연습 기록 보기</Link>
    </>
  )
}
