import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import Button from '../../components/Button'
import LoadError from '../../components/LoadError'
import PageTitle from '../../components/PageTitle'
import { LoadingView, MessageView } from '../../components/StatusView'
import { getMotions } from '../../services/api/content'
import { useLoad } from '../../services/useLoad'
import { useSession } from '../../session/context'
import { levels, type Level } from '../../types/practice'
import LevelSelect from './LevelSelect'
import RecordingConsent from './RecordingConsent'

/** 난이도 선택 → 녹음 동의(없을 때만) → 녹음. 주소의 step=record가 녹음 단계입니다. */
export default function RecordPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { motionId } = useParams()
  const { state } = useSession()
  const [searchParams, setSearchParams] = useSearchParams()
  const motions = useLoad(getMotions)
  // TODO(PENDING): 난이도를 주소의 level로 전달. 전달 방식이 확정되면 맞춰서 수정
  const [level, setLevel] = useState<Level>(
    () => levels.find((item) => item === searchParams.get('level')) ?? 'beginner',
  )

  function renderContent() {
    if (motions.status === 'loading') return <LoadingView />
    if (motions.status === 'error') return <LoadError onRetry={motions.reload} />

    const motion = motions.data.find((item) => item.motionId === motionId)
    if (!motion) {
      return (
        <MessageView
          kind="empty"
          title={t('record.notFound')}
          description={t('record.notFoundDescription')}
          action={<Button onClick={() => void navigate('/practice')}>{t('my.firstAction')}</Button>}
        />
      )
    }
    if (searchParams.get('step') !== 'record') {
      return (
        <LevelSelect
          motion={motion}
          level={level}
          onChange={(next) => {
            setLevel(next)
            setSearchParams({ level: next }, { replace: true })
          }}
          onStart={() => setSearchParams({ level, step: 'record' })}
        />
      )
    }
    if (state.status !== 'member' || !state.info.recordingConsentValid) return <RecordingConsent />

    // TODO(INTEGRATION): 녹음·검토 기능이 만들어지면 여기에 연결하고 motion과 level 전달
    return (
      <MessageView
        kind="empty"
        title={t('status.preparingTitle')}
        description={`${motion.name} · ${t(`level.${level}`)}`}
      />
    )
  }

  return (
    <>
      <PageTitle>{t('page.record')}</PageTitle>
      {renderContent()}
    </>
  )
}
