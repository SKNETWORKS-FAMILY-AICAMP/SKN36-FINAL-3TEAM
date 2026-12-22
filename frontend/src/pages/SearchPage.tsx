import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import PageTitle from '../components/PageTitle'
import SearchForm from '../components/SearchForm'
import { MessageView } from '../components/StatusView'
import styles from './SearchPage.module.css'

// TODO(INTEGRATION): 검색어만 표시. 검색 API가 만들어지면 결과 표시
export default function SearchPage() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const query = params.get('q')?.trim()

  return (
    <>
      <PageTitle>{query ? t('search.resultFor', { query }) : t('page.search')}</PageTitle>
      {/* 태블릿·웹은 위쪽 공통 검색칸을 씁니다. */}
      <div className={styles.mobileSearch}><SearchForm outlined /></div>
      <MessageView
        kind="empty"
        title={t('status.preparingTitle')}
        description={t('status.preparingDescription')}
      />
    </>
  )
}
