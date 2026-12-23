import { useTranslation } from 'react-i18next'

const knownCodes = ['INVALID_CREDENTIALS', 'RATE_LIMITED', 'NETWORK_ERROR', 'TEMPORARILY_UNAVAILABLE'] as const

/** 오류 코드를 화면 문구로 바꿉니다. 모르는 코드는 공통 문구로 보여 줍니다. */
export function useErrorMessage() {
  const { t } = useTranslation()
  return (code: string) => {
    const known = knownCodes.find((item) => item === code)
    return t(`error.${known ?? 'SERVER_ERROR'}`)
  }
}
