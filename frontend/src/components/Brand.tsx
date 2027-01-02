import styles from './Brand.module.css'

// TODO(TEMP): 화면 시안의 임시 로고. 로고가 확정되면 public/favicon.svg와 함께 교체
export default function Brand() {
  return (
    <span className={styles.brand}>
      <svg width="44" height="37" viewBox="0 0 48 40" fill="none" aria-hidden="true">
        <circle cx="24" cy="20" r="15" stroke="var(--color-button)" strokeWidth="4" />
        <path d="M6.5 15.5v9M41.5 15.5v9" stroke="var(--color-button)" strokeWidth="7" strokeLinecap="round" />
        <path d="M19 17v6M24 14v12M29 17v6" stroke="var(--color-primary)" strokeWidth="3" strokeLinecap="round" />
      </svg>
      <span>United Pilates <b>AI</b></span>
    </span>
  )
}
