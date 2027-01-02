import type { ComponentProps } from 'react'
import styles from './BackTextButton.module.css'
import Icon from './Icon'

type BackTextButtonProps = Omit<ComponentProps<'button'>, 'type' | 'className'> & {
  /** 관리자 웹처럼 넓은 화면에서도 작게 둡니다. */
  compact?: boolean
}

/** 화살표와 글자가 있는 뒤로 가기 버튼. 이동은 쓰는 화면이 정합니다. */
export default function BackTextButton({ children, compact = false, ...props }: BackTextButtonProps) {
  return (
    <button {...props} type="button" className={`${styles.back} ${compact ? '' : styles.wide}`}>
      <Icon name="back" size={18} />
      {children}
    </button>
  )
}
