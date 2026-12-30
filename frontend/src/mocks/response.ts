export function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status })
}

export function fail(status: number, code: string, details: unknown = null) {
  return json(status, { code, message: `Mock: ${code}`, details })
}

/** 쪽 번호가 잘못됐을 때의 오류 종류. 서버의 PageSerializer와 같습니다. */
function findPageProblem(value: unknown, max: number) {
  if (!/^\s*[+-]?\d+(\.0*)?\s*$/.test(String(value))) return 'invalid'
  if (Number(value) < 1) return 'min_value'
  return Number(value) > max ? 'max_value' : null
}

type PageQuery = { page?: unknown; pageSize?: unknown }

/**
 * 목록 API의 공통 응답과 쪽 번호 확인 (api.md 1장).
 * 주소에 같은 이름이 여러 번 있으면 마지막 값만 쓰고, 그 값이 비어 있으면(page=) 기본값을 씁니다.
 */
export function toPage<T>(items: T[], query: URLSearchParams | PageQuery) {
  const { page = 1, pageSize = 20 }: PageQuery =
    query instanceof URLSearchParams
      ? Object.fromEntries(Object.entries(Object.fromEntries(query)).filter(([, value]) => value))
      : query
  const problems = Object.entries({ page: findPageProblem(page, 1_000_000), pageSize: findPageProblem(pageSize, 100) })
    .filter(([, problem]) => problem)
  if (problems.length > 0) return fail(400, 'VALIDATION_ERROR', Object.fromEntries(problems))
  const [number, size] = [Number(page), Number(pageSize)]
  const start = (number - 1) * size
  return json(200, { items: items.slice(start, start + size), page: number, pageSize: size, total: items.length })
}
