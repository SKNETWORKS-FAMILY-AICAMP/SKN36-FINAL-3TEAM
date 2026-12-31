import { request } from './client'

export type MotionLink = { motionId: string; name: string; apparatus?: 'mat' | 'reformer' }

/** 서버가 답변 대신 보낸 안내. 화면은 answer 대신 회원 언어의 문구를 보여 줍니다. */
const guides = {
  /** 승인된 교재에서 근거를 찾지 못함 */
  NO_EVIDENCE: 'noEvidence',
  /** 주제만 있고 동작이 없음 */
  ASK_MOTION: 'askMotion',
  /** 이름이 맞는 동작이 여러 개 */
  CHOOSE_MOTION: 'chooseMotion',
  /** 철자가 비슷한 동작을 찾음 */
  DID_YOU_MEAN: 'didYouMean',
  /** 동작만 있고 주제가 없음 */
  CHOOSE_TOPIC: 'chooseTopic',
  MOTION_LIST: 'motionList',
} as const

type Guide = (typeof guides)[keyof typeof guides]

export type ChatAnswer = {
  answer: string
  /** 교재 이름과 쪽. 서버가 적은 문구 그대로 */
  sources: string[]
  motionLinks: MotionLink[]
  guide?: Guide
  /** 되물을 때 고를 동작. chooseTopic이면 회원이 물은 동작 하나 */
  choices: MotionLink[]
  /** motionList에서 조건에 맞는 전체 동작 수 */
  total?: number
}

export type ChatContext = {
  /** 회원이 고른 동작이나 바로 앞에서 답한 동작 */
  motionId?: string
  /** askMotion으로 되묻기 전의 질문 */
  previousQuestion?: string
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
export async function askQuestion(question: string, context: ChatContext = {}): Promise<ChatAnswer> {
  const { code, answer, sources, motionLinks, choices, total } = await request<{
    code?: unknown
    answer?: unknown
    sources?: unknown
    motionLinks?: unknown
    choices?: unknown
    total?: unknown
  }>('POST', '/chat', { question, ...context })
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
