import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router'
import Button from '../components/Button'
import LoadError from '../components/LoadError'
import MotionCards, { MotionCardsLoading } from '../components/MotionCards'
import PageTitle from '../components/PageTitle'
import Pager from '../components/Pager'
import RingRingScene from '../components/RingRingScene'
import SearchForm from '../components/SearchForm'
import { MessageView } from '../components/StatusView'
import { usePaging } from '../components/usePaging'
import { MAX_QUERY_LENGTH, searchMotions } from '../services/api/content'
import { useLoad } from '../services/useLoad'
import styles from './SearchPage.module.css'

function SearchResults({ query }: { query: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const load = useCallback(() => searchMotions(query), [query])
  const results = useLoad(load)
  const { items, pager } = usePaging(results.status === 'ready' ? results.data : [])

  if (results.status === 'loading') return <MotionCardsLoading layout="list" />
  if (results.status === 'error') return <LoadError code={results.code} onRetry={results.reload} title={t('content.loadError')} picture={<RingRingScene motion="contentsError" />} />
  if (results.data.length === 0) {
    return (
      <MessageView
        kind="empty"
        picture={<RingRingScene motion="noResult" />}
        title={t('search.noResults', { query })}
        description={t('search.hint')}
        action={<Button onClick={() => void navigate('/content')}>{t('content.seeAll')}</Button>}
      />
    )
  }

  return (
    <>
      <h2>{t('search.movements')}</h2>
      <MotionCards motions={items} base="/content" layout="list" />
      <Pager {...pager} />
      <div className={styles.scene}><RingRingScene motion="search" size={130} /></div>
    </>
  )
}

export default function SearchPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const query = params.get('q')?.trim()

  function renderResults() {
    if (!query) return <MessageView kind="empty" picture={<RingRingScene motion="search" />} title={t('search.hint')} />
    // 검색창은 긴 글을 막지만 주소로는 열 수 있습니다.
    if (query.length > MAX_QUERY_LENGTH) {
      return <MessageView kind="empty" picture={<RingRingScene motion="noResult" />} title={t('search.tooLong', { max: MAX_QUERY_LENGTH })} />
    }
    return <SearchResults query={query} />
  }

  return (
    <div className={`${styles.page} narrow`}>
      <PageTitle hidden>{query ? t('search.resultFor', { query }) : t('page.search')}</PageTitle>
      {/* 태블릿과 웹은 상단 통합검색을 씁니다. */}
      <div className={styles.search}><SearchForm /></div>
      {renderResults()}
    </div>
  )
}
