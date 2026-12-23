import { useNavigate } from 'react-router'
import Icon from '../../src/components/Icon'
import styles from './Members.module.css'

/** 보던 목록으로 돌아갑니다. 주소를 직접 열어서 이전 화면이 없으면 목록 첫 화면으로 갑니다. */
export default function BackButton({ listPath }: { listPath: string }) {
  const navigate = useNavigate()

  function goBack() {
    const hasPrevious = (window.history.state?.idx ?? 0) > 0
    void (hasPrevious ? navigate(-1) : navigate(listPath, { replace: true }))
  }

  return (
    <button type="button" className={styles.back} onClick={goBack}>
      <Icon name="back" size={20} />
      목록으로
    </button>
  )
}
