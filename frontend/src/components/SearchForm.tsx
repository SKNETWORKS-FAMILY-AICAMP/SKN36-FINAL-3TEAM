import { useRef, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Form, useLocation, useSearchParams } from 'react-router'
import { MAX_QUERY_LENGTH } from '../services/api/content'
import Icon from './Icon'
import styles from './SearchForm.module.css'

export default function SearchForm({ outlined = false }: { outlined?: boolean }) {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const [params] = useSearchParams()
  const inputRef = useRef<HTMLInputElement>(null)
  const query = pathname === '/search' ? (params.get('q') ?? '') : ''

  function clear() {
    inputRef.current!.value = ''
    inputRef.current!.focus()
  }

  function blockBlank(event: FormEvent) {
    if (inputRef.current!.value.trim()) return
    event.preventDefault()
    clear()
  }

  return (
    // key를 바꿔서, 뒤로 가기를 해도 검색칸이 주소의 검색어와 같게 합니다.
    <Form
      key={query}
      action="/search"
      role="search"
      className={`${styles.search} ${outlined ? styles.outlined : ''}`}
      onSubmit={blockBlank}
    >
      <Icon name="search" size={20} />
      <input
        ref={inputRef}
        type="search"
        name="q"
        required
        maxLength={MAX_QUERY_LENGTH}
        defaultValue={query}
        aria-label={t('topbar.search')}
        placeholder={t('topbar.searchPlaceholder')}
      />
      {/* 입력칸이 비어 있으면 CSS로 숨깁니다. */}
      <button type="button" className={styles.clear} aria-label={t('search.clear')} onClick={clear}>
        <Icon name="close" size={18} />
      </button>
    </Form>
  )
}
