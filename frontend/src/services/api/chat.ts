import { request } from './client'

export type MotionLink = { motionId: string; name: string; apparatus?: 'mat' | 'reformer' }

/** 서버가 답변 대신 보낸 안내. 화면은 answer 대신 회원 언어의 문구를 보여 줍니다. */
const guides = {
  /** 승인된 교재에서 근거를 찾지 못함 */
  NO_EVIDENCE: 'noEvidence',
  /** 필라테스와 상관없는 질문이나 인사 */
  OFF_TOPIC: 'offTopic',
  /** 통증, 부상, 질병처럼 의료 판단이 필요한 질문 */
  MEDICAL: 'medical',
  /** 이름이 맞는 동작이 여러 개 */
  CHOOSE_MOTION: 'chooseMotion',
  MOTION_LIST: 'motionList',
} as const

type Guide = (typeof guides)[keyof typeof guides]

export type ChatAnswer = {
  answer: string
  /** 교재 이름과 쪽. 서버가 적은 문구 그대로 */
  sources: string[]
  motionLinks: MotionLink[]
  guide?: Guide
  /** 되물을 때 고를 동작 */
  choices: MotionLink[]
  /** motionList에서 조건에 맞는 전체 동작 수 */
  total?: number
}

/** 질문할 교재. 서버는 고른 교재에서만 찾습니다. */
export type Manual = 'mat' | 'reformer'

export type ChatContext = {
  /** 회원이 고른 동작이나 바로 앞에서 답한 동작 */
  motionId?: string
  /** 바로 앞에서 보여 준 동작 목록. "두 번째 거"를 찾을 때 씁니다. */
  listedMotionIds?: string[]
  /** 최근 문답. 서버는 저장하지 않습니다. */
  history?: { question: string; answer: string }[]
}

/** 서버의 max_length와 같습니다. */
export const MAX_QUESTION_LENGTH = 100

function isMotionLink(link: Partial<MotionLink> | null): link is MotionLink {
  return (
    typeof link?.motionId === 'string' &&
    /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(link.motionId) &&
    link.motionId.length <= 64 &&
    typeof link.name === 'string' &&
    link.name.trim().length > 0
  )
}

/** 답변이 없거나 비어 있으면 오류로 처리하고, 형식이 맞지 않는 출처와 링크는 뺍니다. */
export async function askQuestion(question: string, manual: Manual, context: ChatContext = {}): Promise<ChatAnswer> {
  const { code, answer, sources, motionLinks, choices, total } = await request<{
    code?: unknown
    answer?: unknown
    sources?: unknown
    motionLinks?: unknown
    choices?: unknown
    total?: unknown
  }>('POST', '/chat', { question, manual, ...context })
  if (typeof answer !== 'string' || !answer.trim()) throw new Error('Invalid chatbot response.')

  return {
    answer,
    sources: Array.isArray(sources) ? sources.filter((source) => typeof source === 'string') : [],
    motionLinks: Array.isArray(motionLinks) ? motionLinks.filter(isMotionLink) : [],
    // 출처가 비어 있다는 것만으로는 판단하지 않습니다.
    guide: typeof code === 'string' && Object.hasOwn(guides, code) ? guides[code as keyof typeof guides] : undefined,
    choices: Array.isArray(choices) ? choices.filter(isMotionLink) : [],
    total: typeof total === 'number' ? total : undefined,
  }
}
