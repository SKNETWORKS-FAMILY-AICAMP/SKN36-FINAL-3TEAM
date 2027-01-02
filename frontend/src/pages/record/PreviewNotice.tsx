import { useTranslation } from 'react-i18next'
import Notice from '../../components/Notice'
import { evaluationConnected, recorderConnected } from './connected'

/** 아직 연결하지 않은 기능을 실제로 되는 것처럼 보이지 않게 알립니다. */
export default function PreviewNotice({ about }: { about: 'recorder' | 'evaluation' }) {
  const { t } = useTranslation()
  if (about === 'recorder' ? recorderConnected : evaluationConnected) return null
  return <Notice>{t(about === 'recorder' ? 'record.notRecording' : 'feedback.notEvaluated')}</Notice>
}
