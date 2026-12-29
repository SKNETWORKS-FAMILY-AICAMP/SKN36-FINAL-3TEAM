const LAST_PAGE = 1_000_000

/** 주소의 page 값. 서버가 받는 범위(1~1,000,000)가 아니면 첫 페이지로 봅니다. */
export function readPage(params: URLSearchParams) {
  const page = Number(params.get('page'))
  return Number.isInteger(page) && page >= 1 && page <= LAST_PAGE ? page : 1
}
