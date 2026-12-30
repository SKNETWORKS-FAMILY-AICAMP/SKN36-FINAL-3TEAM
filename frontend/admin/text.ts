import { ApiError, getErrorCode } from '../src/services/api/client'
import { formatDateTime as formatInSydney } from '../src/components/format'
import type { DeletionItem, DeletionStatus, Member } from './types'

export const memberTypeText = { student: '수강생', general: '일반' }

// "내부 삭제 완료"는 우리 DB와 파일 저장소에서 지운 것만 뜻합니다. (security.md 7장)
export const deletionStatusText: Record<DeletionStatus, string> = {
  received: '접수',
  processing: '삭제 처리 중',
  partial_failed: '일부 실패',
  completed: '내부 삭제 완료',
  cancelled: '취소됨',
}

export const itemText: Record<DeletionItem['item'], string> = {
  recording: '녹음 파일',
  practice: '전사문·평가 결과·연습 기록',
  chat: '챗봇 대화',
  inquiry: '문의',
  profile: '회원 정보·로그인 정보',
}

export const itemStatusText: Record<DeletionItem['status'], string> = {
  pending: '대기',
  success: '성공',
  failed: '실패',
}

/** 이메일과 UP ID는 비어 있을 수 있습니다. 탈퇴가 끝난 회원은 둘 다 없습니다. */
export function getMemberName({ email, upId, userId }: Pick<Member, 'email' | 'upId' | 'userId'>) {
  return email ?? upId ?? `회원 번호 ${userId}`
}

/** 시드니 기준 날짜와 시각. 없으면 — */
export function formatDateTime(value: string | null) {
  return value ? formatInSydney(value, 'ko') : '—'
}

const errorText: Record<string, string> = {
  RATE_LIMITED: '시도 횟수가 많아요. 잠시 뒤 다시 시도해 주세요.',
  OTP_LOCKED: '여러 번 틀려서 OTP가 잠겼어요. 서버 담당에게 새로 등록해 달라고 문의해 주세요.',
  NETWORK_ERROR: '연결하지 못했어요. 인터넷을 확인하고 다시 시도해 주세요.',
  TEMPORARILY_UNAVAILABLE: '지금은 이용할 수 없어요. 잠시 뒤 다시 시도해 주세요.',
}

export function getErrorText(code: string) {
  return errorText[code] ?? '문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.'
}

const invalidStateText: Record<string, string> = {
  not_due: '아직 7일이 지나지 않아 삭제를 시작할 수 없어요.',
  already_started: '이미 삭제를 시작한 요청이에요.',
  cancelled: '회원이 탈퇴를 취소했어요.',
  nothing_to_retry: '다시 처리할 항목이 없어요.',
  not_approved: '삭제·보관 기준이 승인되기 전에는 처리할 수 없어요.',
}

/** INVALID_STATE 오류의 이유 */
export function getInvalidStateText(details: unknown) {
  const reason = (details as { reason?: string } | null)?.reason ?? ''
  return invalidStateText[reason] ?? '요청 상태가 바뀌어 처리하지 못했어요.'
}

/**
 * 저장에 실패한 것이 아니라 저장됐는지 알 수 없는 경우입니다.
 * 연결이 끊겼거나, 서버가 도중에 오류를 냈거나, 서버가 확인하지 못했다고 알린 경우입니다.
 */
export function isUnconfirmed(error: unknown) {
  const code = getErrorCode(error)
  if (code === 'NETWORK_ERROR' || code === 'SERVER_ERROR') return true
  return error instanceof ApiError && (error.details as { save?: string } | null)?.save === 'unconfirmed'
}

export const unconfirmedText = '저장됐는지 확인하지 못했어요. 목록에서 확인한 뒤 다시 저장해 주세요.'
