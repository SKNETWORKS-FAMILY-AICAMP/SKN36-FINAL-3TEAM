import { request } from './client'

type MotionLink = { motionId: string; name: string }

export type ChatAnswer = {
  answer: string
  /** 교재 이름과 쪽. 서버가 적은 문구 그대로 */
  sources: string[]
  motionLinks: MotionLink[]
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
export async function askQuestion(question: string): Promise<ChatAnswer> {
  const { answer, sources, motionLinks } = await request<Partial<Record<keyof ChatAnswer, unknown>>>(
    'POST',
    '/chat',
    { question },
  )
  if (typeof answer !== 'string' || !answer.trim()) throw new Error('Invalid chatbot response.')

  return {
    answer,
    sources: Array.isArray(sources) ? sources.filter((source) => typeof source === 'string') : [],
    motionLinks: Array.isArray(motionLinks) ? motionLinks.filter(isMotionLink) : [],
  }
}
