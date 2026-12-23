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

/** 불러오지 못한 이유. 인터넷이 끊긴 경우만 연결을 확인하라고 안내합니다. */
export function getLoadErrorKey(code: string) {
  return code === 'NETWORK_ERROR' ? 'status.connectionDescription' : 'status.serverDescription'
}
