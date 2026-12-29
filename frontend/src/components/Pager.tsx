import { useTranslation } from 'react-i18next'
import Button from './Button'
import styles from './Pager.module.css'

type PagerProps = { page: number; pageSize: number; total: number; onMove: (page: number) => void }

/** 이전·다음 버튼. 한 페이지면 보이지 않습니다. */
export default function Pager({ page, pageSize, total, onMove }: PagerProps) {
  const { t } = useTranslation()
  const last = Math.max(1, Math.ceil(total / pageSize))
  if (last === 1) return null
  return (
    <nav className={styles.pager} aria-label={t('pager.label')}>
      <Button variant="secondary" disabled={page <= 1} onClick={() => onMove(page - 1)}>{t('pager.previous')}</Button>
      <span>{page} / {last}</span>
      <Button variant="secondary" disabled={page >= last} onClick={() => onMove(page + 1)}>{t('pager.next')}</Button>
    </nav>
  )
}
