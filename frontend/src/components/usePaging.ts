import { useSearchParams } from 'react-router'

/** 받아 둔 목록을 나눠 보여 줍니다. 상세에 다녀와도 남도록 쪽 번호를 주소의 page에 둡니다. */
export function usePaging<T>(items: T[], pageSize = 12) {
  const [searchParams, setSearchParams] = useSearchParams()
  const last = Math.max(1, Math.ceil(items.length / pageSize))
  const asked = Number(searchParams.get('page'))
  // 주소를 잘못 적었거나 동작이 줄었으면 있는 쪽을 보여 줍니다.
  const page = Number.isInteger(asked) ? Math.min(Math.max(asked, 1), last) : 1

  function onMove(next: number) {
    setSearchParams((now) => {
      now.set('page', String(next))
      return now
    }, { replace: true })
  }

  return {
    items: items.slice((page - 1) * pageSize, page * pageSize),
    pager: { page, pageSize, total: items.length, onMove },
  }
}
