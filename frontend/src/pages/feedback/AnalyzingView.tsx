import { useTranslation } from 'react-i18next'
import { useFocusMode } from '../../app/useFocusMode'
import Icon from '../../components/Icon'
import RingRingScene from '../../components/RingRingScene'
import PreviewNotice from '../record/PreviewNotice'
import styles from './Feedback.module.css'

/** 서버는 어느 단계인지 알려 주지 않으므로, 끝난 단계처럼 체크 표시를 하지 않습니다. */
export default function AnalyzingView() {
  const { t } = useTranslation()
  useFocusMode()

  return (
    <div className={`${styles.status} form-width`}>
      <PreviewNotice about="evaluation" />
      <div className={styles.scene}>
        <RingRingScene motion="analyzing" size={237} />
        <h2 role="status">{t('feedback.analyzing')}</h2>
      </div>
      <ul className={`${styles.steps} card`}>
        <li><span><Icon name="document" size={20} /></span><strong>{t('feedback.transcribing')}</strong></li>
        <li><span><Icon name="search" size={20} /></span><strong>{t('feedback.scoring')}</strong></li>
      </ul>
      <p className={styles.hint}>{t('feedback.analyzingHint')}</p>
    </div>
  )
}
