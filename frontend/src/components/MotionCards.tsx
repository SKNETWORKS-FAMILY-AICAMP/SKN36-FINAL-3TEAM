import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import type { Motion } from '../types/content'
import Icon from './Icon'
import styles from './MotionCards.module.css'
import { motionPicture } from './motionPicture'

/** cards: 웹에서 그림이 큰 카드, rows: 넓으면 여러 칸인 한 줄 카드, list: 항상 한 칸 */
type MotionLayout = 'cards' | 'rows' | 'list'

type MotionCardsProps = {
  motions: Motion[]
  /** 누르면 이 주소 아래의 동작으로 갑니다. */
  base: '/content' | '/practice/record'
  layout: MotionLayout
}

/** 동작 카드 목록 */
export default function MotionCards({ motions, base, layout }: MotionCardsProps) {
  const { t } = useTranslation()
  return (
    <ul className={`${styles.list} ${styles[layout]}`}>
      {motions.map(({ motionId, name, apparatus }) => (
        <li key={motionId}>
          <Link className="card" to={`${base}/${encodeURIComponent(motionId)}`}>
            <img src={motionPicture[apparatus]} alt="" />
            <span className={styles.text}>
              <strong>{name}</strong>
              <small>{t(`apparatus.${apparatus}`)}</small>
            </span>
            <Icon name="chevron" size={20} />
          </Link>
        </li>
      ))}
    </ul>
  )
}

/** 동작 목록을 불러오는 동안의 빈 카드 */
export function MotionCardsLoading({ layout }: Pick<MotionCardsProps, 'layout'>) {
  const { t } = useTranslation()
  return (
    <div className={`${styles.list} ${styles[layout]} ${styles.loading}`} role="status">
      <span className="visually-hidden">{t('status.loading')}</span>
      {Array.from({ length: 6 }, (_, index) => (
        <div key={index} className="card" aria-hidden="true"><i /><i /></div>
      ))}
    </div>
  )
}
