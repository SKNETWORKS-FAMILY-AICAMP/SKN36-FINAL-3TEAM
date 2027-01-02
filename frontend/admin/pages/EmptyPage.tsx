import Button from '../../src/components/Button'
import { MessageView } from '../../src/components/StatusView'

/** 목록에 보여 줄 것이 없을 때. 다른 쪽에는 남아 있으면 첫 쪽으로 갈 수 있게 합니다. */
export default function EmptyPage({ total, title, onFirst }: { total: number; title: string; onFirst: () => void }) {
  if (total === 0) return <MessageView kind="empty" title={title} />
  return (
    <MessageView
      kind="empty"
      title="이 쪽에는 남은 항목이 없어요"
      action={<Button onClick={onFirst}>첫 쪽으로</Button>}
    />
  )
}
