import { MessageView } from '../../src/components/StatusView'
import { useTitle } from '../layout/useTitle'

export default function PreparingPage({ title }: { title: string }) {
  useTitle(title)
  return (
    <>
      <h1>{title}</h1>
      <MessageView kind="empty" title="준비 중인 화면이에요" />
    </>
  )
}
