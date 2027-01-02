export const apparatuses = ['mat', 'reformer'] as const
export type Apparatus = (typeof apparatuses)[number]

// TODO(PENDING): 화면에 필요한 값만 적은 임시 형식. 콘텐츠 API가 확정되면 맞춰서 수정
export type Motion = {
  motionId: string
  /** 영어 이름을 그대로 보여 줍니다. */
  name: string
  apparatus: Apparatus
}

export type MotionDetail = Motion & {
  videoUrl: string | null
  captionsUrl?: string | null
  englishScript?: string | null
  source?: {
    title: string
    edition: string
    pageStart: number
    pageEnd: number
  }
}

/** 초급에는 문장, 중급에는 키워드를 보여 줍니다. 영어를 그대로 씁니다. */
export type CueHint = { sentence: string; keywords: string[] }
