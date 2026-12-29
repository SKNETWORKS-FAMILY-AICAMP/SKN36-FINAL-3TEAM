import { useTranslation } from 'react-i18next'
import Button from './Button'
import Modal from './Modal'

type ConsentDocumentModalProps = {
  open: boolean
  title: string
  content?: string
  /** 닫기나 Esc는 false, 동의는 true */
  onClose: (agree: boolean) => void
}

/** 동의 문서를 읽는 창. 약관과 녹음 동의가 같이 씁니다. */
export default function ConsentDocumentModal({ open, title, content, onClose }: ConsentDocumentModalProps) {
  const { t } = useTranslation()
  return (
    <Modal
      open={open}
      title={title}
      onClose={() => onClose(false)}
      actions={
        <>
          <Button variant="secondary" onClick={() => onClose(false)}>{t('action.close')}</Button>
          <Button onClick={() => onClose(true)}>{t('terms.agree')}</Button>
        </>
      }
    >
      {content}
    </Modal>
  )
}
