import type { ComponentProps } from 'react'
import styles from './BackTextButton.module.css'
import Icon from './Icon'

type BackTextButtonProps = Omit<ComponentProps<'button'>, 'type' | 'className'> & { iconSize?: number }

/** 화살표와 글자가 있는 뒤로 가기 버튼. 이동은 쓰는 화면이 정합니다. */
export default function BackTextButton({ iconSize, children, ...props }: BackTextButtonProps) {
  return (
    <button {...props} type="button" className={styles.back}>
      <Icon name="back" size={iconSize} />
      {children}
    </button>
  )
}
