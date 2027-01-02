import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import Button from '../components/Button'
import Icon from '../components/Icon'
import LoadError from '../components/LoadError'
import { RingRingCard } from '../components/RingRingScene'
import { LoadingView, MessageView } from '../components/StatusView'
import type { Language } from '../i18n'
import { getFaqs, getInquiries } from '../services/api/support'
import { useLoad } from '../services/useLoad'
import InquiryItems from './my/InquiryItems'
import styles from './HelpPage.module.css'

/** 도움말에 보여 줄 최근 문의 수 */
const RECENT_INQUIRIES = 2

const loadInquiries = () => getInquiries(1)

export default function HelpPage() {
  const { t, i18n } = useTranslation()
  const language = i18n.language as Language
  const load = useCallback(() => getFaqs(language), [language])
  const faqs = useLoad(load)
  const inquiries = useLoad(loadInquiries)
  const navigate = useNavigate()

  function renderFaqs() {
    if (faqs.status === 'loading') return <LoadingView />
    if (faqs.status === 'error') return <LoadError code={faqs.code} onRetry={faqs.reload} />
    if (faqs.data.items.length === 0) return <MessageView kind="empty" title={t('help.empty')} />
    return (
      <ul className={`${styles.list} card`}>
        {faqs.data.items.map(({ id, question, answer }) => (
          <li key={id}>
            <details>
              <summary>
                {question}
                <Icon name="chevron" size={20} />
              </summary>
              <p className={`${styles.answer} user-text`}>{answer}</p>
            </details>
          </li>
        ))}
      </ul>
    )
  }

  function renderInquiries() {
    if (inquiries.status === 'loading') return <LoadingView />
    if (inquiries.status === 'error') return <LoadError code={inquiries.code} onRetry={inquiries.reload} />
    const { items, total } = inquiries.data
    if (total === 0) return <p className={`${styles.empty} card`}>{t('inquiry.empty')}</p>
    return (
      <>
        <InquiryItems items={items.slice(0, RECENT_INQUIRIES)} />
        {total > RECENT_INQUIRIES && <Link className={styles.all} to="/my/inquiries">{t('my.seeAll')}</Link>}
      </>
    )
  }

  return (
    <div className={`${styles.page} narrow`}>
      <RingRingCard motion="help" tone="sand" size={120}>
        <h1 className={styles.heading}>{t('help.heading')}</h1>
      </RingRingCard>
      <h2 className={styles.more}>{t('help.faq')}</h2>
      {renderFaqs()}
      <h2 className={styles.more}>{t('inquiry.history')}</h2>
      {renderInquiries()}
      <Button className={styles.send} onClick={() => void navigate('/my/inquiries')}>{t('inquiry.send')}</Button>
    </div>
  )
}
