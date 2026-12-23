import Button from '../../src/components/Button'
import type { Page } from '../types'
import styles from './Members.module.css'

export default function Pager({ page, pageSize, total, onMove }: Omit<Page<unknown>, 'items'> & { onMove: (page: number) => void }) {
  const last = Math.max(1, Math.ceil(total / pageSize))
  if (last === 1) return null
  return (
    <nav className={styles.pager} aria-label="페이지">
      <Button variant="secondary" disabled={page <= 1} onClick={() => onMove(page - 1)}>이전</Button>
      <span>{page} / {last}</span>
      <Button variant="secondary" disabled={page >= last} onClick={() => onMove(page + 1)}>다음</Button>
    </nav>
  )
}
