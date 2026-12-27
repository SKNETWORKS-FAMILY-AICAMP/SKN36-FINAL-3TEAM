import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import LoadError from '../components/LoadError'
import PageTitle from '../components/PageTitle'
import SearchForm from '../components/SearchForm'
import { LoadingView, MessageView } from '../components/StatusView'
import { searchMotions } from '../services/api/content'
import { useLoad } from '../services/useLoad'
import cards from './content/ContentPage.module.css'
import styles from './SearchPage.module.css'

function SearchResults({ query }: { query: string }) {
  const { t } = useTranslation()
  const load = useCallback(() => searchMotions(query), [query])
  const results = useLoad(load)

  if (results.status === 'loading') return <LoadingView />
  if (results.status === 'error') return <LoadError code={results.code} onRetry={results.reload} />
  if (results.data.length === 0) return <MessageView kind="empty" title={t('search.noResults')} />

  return (
    <ul className={cards.list}>
      {results.data.map(({ motionId, name, apparatus }) => (
        <li key={motionId}>
          <Link className={cards.card} to={`/content/${encodeURIComponent(motionId)}`}>
            <div>
              <strong>{name}</strong>
              <div>{t(`apparatus.${apparatus}`)}</div>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  )
}

export default function SearchPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const query = params.get('q')?.trim()

  return (
    <>
      <PageTitle>{query ? t('search.resultFor', { query }) : t('page.search')}</PageTitle>
      <div className={styles.mobileSearch}><SearchForm outlined /></div>
      {query && <SearchResults query={query} />}
    </>
  )
}
