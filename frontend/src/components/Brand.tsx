import styles from './Brand.module.css'

// 로고가 정해지기 전까지 글자로만 표시합니다.
export default function Brand({ short = false }: { short?: boolean }) {
  if (short) return <span className={styles.brand}><abbr title="United Pilates AI">UP</abbr></span>
  return <span className={styles.brand}>United Pilates <small>AI</small></span>
}
