import { useNavigate } from 'react-router'

/** 이전 화면으로 갑니다. 주소를 직접 열어서 이전 화면이 없으면 상위 화면으로 갑니다. */
export function useGoBack() {
  const navigate = useNavigate()
  return (parent: string) => {
    const hasPrevious = (window.history.state?.idx ?? 0) > 0
    void (hasPrevious ? navigate(-1) : navigate(parent, { replace: true }))
  }
}
