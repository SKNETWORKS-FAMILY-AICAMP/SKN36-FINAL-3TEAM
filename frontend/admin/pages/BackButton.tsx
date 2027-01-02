import { useLocation } from 'react-router'
import BackTextButton from '../../src/components/BackTextButton'
import { useGoBack } from '../../src/components/useGoBack'
import styles from './Members.module.css'

/** 보던 목록으로 돌아갑니다. 문의나 탈퇴 요청 상세에서 왔으면(MemberLink) 그 상세로 돌아갑니다. */
export default function BackButton({ listPath }: { listPath: string }) {
  const goBack = useGoBack()
  const { state } = useLocation()
  const fromDetail = Boolean((state as { fromDetail?: boolean } | null)?.fromDetail)
  return (
    <div className={styles.back}>
      <BackTextButton compact onClick={() => goBack(listPath)}>{fromDetail ? '이전 화면으로' : '목록으로'}</BackTextButton>
    </div>
  )
}
