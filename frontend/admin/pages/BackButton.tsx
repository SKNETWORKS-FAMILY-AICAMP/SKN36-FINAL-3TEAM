import BackTextButton from '../../src/components/BackTextButton'
import { useGoBack } from '../../src/components/useGoBack'

/** 보던 목록으로 돌아갑니다. */
export default function BackButton({ listPath }: { listPath: string }) {
  const goBack = useGoBack()
  return <BackTextButton iconSize={20} onClick={() => goBack(listPath)}>목록으로</BackTextButton>
}
