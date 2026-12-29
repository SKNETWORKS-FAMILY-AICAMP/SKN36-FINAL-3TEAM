/** 목록 API의 공통 응답 모양 (api.md 1장) */
export type Page<T> = { items: T[]; page: number; pageSize: number; total: number }
