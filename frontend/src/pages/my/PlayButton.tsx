import { useTranslation } from 'react-i18next'
import Icon from '../../components/Icon'
import styles from './HistoryPage.module.css'

type PlayButtonProps = {
  name: string
  /** 재생 중이거나 재생을 준비하는 중 */
  active: boolean
  loading: boolean
  onPlay: () => void
  onStop: () => void
}

export default function PlayButton({ name, active, loading, onPlay, onStop }: PlayButtonProps) {
  const { t } = useTranslation()

  return (
    <button
      type="button"
      className={styles.play}
      aria-label={t(active ? 'history.stop' : 'history.play', { name })}
      aria-busy={loading || undefined}
      onClick={active ? onStop : onPlay}
    >
      <span><Icon name={active ? 'stop' : 'play'} size={18} /></span>
    </button>
  )
}
