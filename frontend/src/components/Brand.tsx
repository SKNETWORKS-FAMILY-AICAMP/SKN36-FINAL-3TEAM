import styles from './Brand.module.css'

// TODO(TEMP): 글자로만 표시. 로고가 확정되면 public/favicon.svg와 함께 교체
export default function Brand({ short = false }: { short?: boolean }) {
  if (short) return <span className={styles.brand}><abbr title="United Pilates AI">UP</abbr></span>
  return <span className={styles.brand}>United Pilates <small>AI</small></span>
}
