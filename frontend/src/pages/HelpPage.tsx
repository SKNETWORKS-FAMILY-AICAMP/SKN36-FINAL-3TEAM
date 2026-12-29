import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Icon from '../components/Icon'
import LoadError from '../components/LoadError'
import PageTitle from '../components/PageTitle'
import { LoadingView, MessageView } from '../components/StatusView'
import { request } from '../services/api/client'
import { useLoad } from '../services/useLoad'
import styles from './HelpPage.module.css'

type FaqItem = { id: string; question: string; answer: string }

export default function HelpPage() {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage ?? 'en'
  const load = useCallback(
    () => request<{ items: FaqItem[] }>('GET', `/faqs?${new URLSearchParams({ language })}`),
    [language],
  )
  const faqs = useLoad(load)

  function renderFaqs() {
    if (faqs.status === 'loading') return <LoadingView />
    if (faqs.status === 'error') return <LoadError code={faqs.code} onRetry={faqs.reload} />
    if (faqs.data.items.length === 0) return <MessageView kind="empty" title={t('help.empty')} />
    return (
      <ul className={styles.list}>
        {faqs.data.items.map(({ id, question, answer }) => (
          <li key={id}>
            <details>
              <summary>
                {question}
                <Icon name="chevron" size={20} />
              </summary>
              <p className={styles.answer}>{answer}</p>
            </details>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <div className={styles.page}>
      <PageTitle>{t('page.help')}</PageTitle>
      <h2>{t('help.faq')}</h2>
      {renderFaqs()}
      <h2 className={styles.more}>{t('help.more')}</h2>
      <Link className={styles.inquiry} to="/my/inquiries">
        <Icon name="mail" size={22} />
        <span>{t('inquiry.title')}</span>
        <Icon name="chevron" size={20} />
      </Link>
    </div>
  )
}
