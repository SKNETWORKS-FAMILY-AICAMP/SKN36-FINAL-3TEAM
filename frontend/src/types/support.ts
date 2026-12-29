/** 고른 언어의 번역이 없으면 서버가 영어로 보냅니다. */
export type FaqItem = { id: string; question: string; answer: string }

/** answer가 null이면 답변 대기 */
export type Inquiry = { id: string; body: string; createdAt: string; answer: string | null }

export type InquiryList = { items: Inquiry[]; page: number; pageSize: number; total: number }
