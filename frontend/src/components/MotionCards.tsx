import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import type { Motion } from '../types/content'
import styles from './MotionCards.module.css'
import { motionPicture } from './motionPicture'

type MotionCardsProps = {
  motions: Motion[]
  /** 누르면 이 주소 아래의 동작으로 갑니다. */
  base: '/content' | '/practice/record'
  action: string
  showApparatus?: boolean
}

/** 동작 카드 목록 */
export default function MotionCards({ motions, base, action, showApparatus = false }: MotionCardsProps) {
  const { t } = useTranslation()
  return (
    <ul className={styles.list}>
      {motions.map(({ motionId, name, apparatus }) => (
        <li key={motionId}>
          <Link to={`${base}/${encodeURIComponent(motionId)}`}>
            <img src={motionPicture[apparatus]} alt="" />
            <span className={styles.text}>
              <strong>{name}</strong>
              {showApparatus && <small>{t(`apparatus.${apparatus}`)}</small>}
              <span>{action} ›</span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}
