import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import LoadError from '../components/LoadError'
import PageTitle from '../components/PageTitle'
import { LoadingView, MessageView } from '../components/StatusView'
import { request } from '../services/api/client'
import { useLoad } from '../services/useLoad'

type FaqItem = { id: string; question: string; answer: string }

export default function HelpPage() {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage ?? 'en'
  const load = useCallback(
    () => request<{ items: FaqItem[] }>('GET', `/faqs?${new URLSearchParams({ language })}`),
    [language],
  )
  const faqs = useLoad(load)

  return (
    <>
      <PageTitle>{t('page.help')}</PageTitle>
      {faqs.status === 'loading' && <LoadingView />}
      {faqs.status === 'error' && <LoadError code={faqs.code} onRetry={faqs.reload} />}
      {faqs.status === 'ready' && (
        faqs.data.items.length === 0
          ? <MessageView kind="empty" title={t('help.empty')} />
          : <ul>{faqs.data.items.map(({ id, question, answer }) => (
              <li key={id}>
                <details>
                  <summary>{question}</summary>
                  <p style={{ whiteSpace: 'pre-wrap' }}>{answer}</p>
                </details>
              </li>
            ))}</ul>
      )}
    </>
  )
}
