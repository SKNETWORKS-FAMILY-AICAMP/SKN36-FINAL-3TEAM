import { useTranslation } from 'react-i18next'

/** 날짜는 기기의 시간대와 상관없이 시드니 기준으로 보여 줍니다. (frontend.md 7장) */
const TIME_ZONE = 'Australia/Sydney'
const dateLocales: Record<string, string> = { en: 'en-US', ko: 'ko-KR', zh: 'zh-CN' }

export function getSydneyHour(now: Date): number {
  const hour = new Intl.DateTimeFormat('en-US', { timeZone: TIME_ZONE, hour: 'numeric', hourCycle: 'h23' })
  return Number(hour.format(now))
}

/** Dec 18. 올해가 아니면 연도도 씁니다. */
export function formatDate(value: string, language: string, now = new Date()): string {
  const date = new Date(value)
  const year = new Intl.DateTimeFormat('en-US', { timeZone: TIME_ZONE, year: 'numeric' })
  return new Intl.DateTimeFormat(dateLocales[language], {
    timeZone: TIME_ZONE,
    month: 'short',
    day: 'numeric',
    year: year.format(date) === year.format(now) ? undefined : 'numeric',
  }).format(date)
}

/** 날짜와 시각을 시드니 기준으로 함께 표시합니다. */
export function formatDateTime(value: string, language?: string): string {
  const locale = language ? (dateLocales[language] ?? language) : undefined
  return new Intl.DateTimeFormat(locale, {
    timeZone: TIME_ZONE,
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(value))
}

export function useDateFormat() {
  const { i18n } = useTranslation()
  return (value: string) => formatDate(value, i18n.language)
}

/** 점수가 없으면 —로 표시합니다. */
export function formatScore(score: number | null): string {
  return score === null ? '—' : `${score}%`
}
