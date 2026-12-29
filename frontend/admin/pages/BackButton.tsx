import Icon from '../../src/components/Icon'
import { useGoBack } from '../../src/components/useGoBack'
import styles from './Members.module.css'

/** 보던 목록으로 돌아갑니다. */
export default function BackButton({ listPath }: { listPath: string }) {
  const goBack = useGoBack()

  return (
    <button type="button" className={styles.back} onClick={() => goBack(listPath)}>
      <Icon name="back" size={20} />
      목록으로
    </button>
  )
}
