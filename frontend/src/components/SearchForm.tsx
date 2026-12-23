import { useTranslation } from 'react-i18next'
import { Form, useLocation, useSearchParams } from 'react-router'
import Icon from './Icon'
import styles from './SearchForm.module.css'

export default function SearchForm({ outlined = false }: { outlined?: boolean }) {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const [params] = useSearchParams()
  const query = pathname === '/search' ? (params.get('q') ?? '') : ''

  // TODO(LATER): 공백만 입력하면 검색하지 않도록 디자인 최종 검수 때 수정
  return (
    // key를 바꿔서, 뒤로 가기를 해도 검색칸이 주소의 검색어와 같게 합니다.
    <Form
      key={query}
      action="/search"
      role="search"
      className={`${styles.search} ${outlined ? styles.outlined : ''}`}
    >
      <Icon name="search" size={20} />
      <input
        type="search"
        name="q"
        required
        defaultValue={query}
        aria-label={t('topbar.search')}
        placeholder={t('topbar.searchPlaceholder')}
      />
    </Form>
  )
}
