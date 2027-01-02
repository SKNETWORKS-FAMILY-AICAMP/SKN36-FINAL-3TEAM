import { useSearchParams } from 'react-router'
import { getMotions } from '../services/api/content'
import { useLoad } from '../services/useLoad'
import { apparatuses, type Apparatus, type Motion } from '../types/content'

/** 아직 고르지 않았을 때 보여 줄 기구. 동작이 있는 첫 기구이고, 동작이 하나도 없으면 첫 기구입니다. */
function getDefaultApparatus(motions: Motion[]): Apparatus {
  return apparatuses.find((item) => motions.some(({ apparatus }) => apparatus === item)) ?? apparatuses[0]
}

/** 고른 기구의 동작. 다른 화면에 다녀와도 남도록 고른 기구를 주소의 apparatus에 둡니다. */
export function useApparatusMotions() {
  const [searchParams, setSearchParams] = useSearchParams()
  const motions = useLoad(getMotions)
  const chosen = apparatuses.find((apparatus) => apparatus === searchParams.get('apparatus'))
  const selected = chosen ?? (motions.status === 'ready' ? getDefaultApparatus(motions.data) : undefined)

  return {
    motions,
    selected,
    items: motions.status === 'ready' ? motions.data.filter(({ apparatus }) => apparatus === selected) : [],
    select: (apparatus: Apparatus) => setSearchParams({ apparatus }, { replace: true, preventScrollReset: true }),
  }
}
