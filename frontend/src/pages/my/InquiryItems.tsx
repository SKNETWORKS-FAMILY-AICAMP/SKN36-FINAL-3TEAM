import { useTranslation } from 'react-i18next'
import { formatDateTime } from '../../components/format'
import type { InquiryList } from '../../types/support'
import styles from './InquiriesPage.module.css'

/** 내 문의와 답변. 문의 화면과 도움말이 같이 씁니다. */
export default function InquiryItems({ items }: { items: InquiryList['items'] }) {
  const { t, i18n } = useTranslation()
  return (
    <ul className={styles.list}>
      {items.map(({ id, body, createdAt, answer }) => (
        <li key={id} className="card">
          <div className={styles.meta}>
            <time dateTime={createdAt}>{formatDateTime(createdAt, i18n.language)}</time>
            <span className={styles.status} data-answered={answer !== null}>
              {t(answer === null ? 'inquiry.pending' : 'inquiry.answered')}
            </span>
          </div>
          <p className="user-text">{body}</p>
          {answer !== null && (
            <div className={styles.answer}>
              <strong>{t('inquiry.answer')}</strong>
              <p className="user-text">{answer}</p>
            </div>
          )}
        </li>
      ))}
    </ul>
  )
}
