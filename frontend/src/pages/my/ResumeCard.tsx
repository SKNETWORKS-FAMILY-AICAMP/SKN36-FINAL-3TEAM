import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import { motionPicture } from '../../components/motionPicture'
import type { Dashboard } from '../../types/practice'
import styles from './ResumeCard.module.css'
import type { Motions } from './useMotions'

type ResumeCardProps = {
  resume: Dashboard['resume']
  motions: Motions
}

/** 이어서 하기. 연습한 적이 없으면 첫 연습을 안내합니다. */
export default function ResumeCard({ resume, motions }: ResumeCardProps) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  // TODO(PENDING): 이어서 할 동작이 없어졌으면 첫 연습 안내를 표시. 처리 방법이 확정되면 맞춰서 수정
  const motion = motions.items?.find(({ motionId }) => motionId === resume?.motionId)

  return (
    <section className={styles.card}>
      <div className={styles.text}>
        {resume && (motion || !motions.items) ? (
          <>
            <p className={styles.label}>{t('my.resume')}</p>
            <h2>{motion?.name ?? resume.motionId}</h2>
            <p>{motion && `${t(`apparatus.${motion.apparatus}`)} · `}{t(`level.${resume.level}`)}</p>
            {motions.failed && <p>{t('my.resumeUnavailable')}</p>}
            {/* 동작을 확인하지 못했으면 녹음 화면으로 보내지 않습니다. */}
            <Button
              disabled={!motion}
              onClick={() =>
                void navigate(`/practice/record/${encodeURIComponent(resume.motionId)}?level=${resume.level}`)
              }
            >
              {t('my.resumeAction')}
              <span aria-hidden="true">→</span>
            </Button>
          </>
        ) : (
          <>
            <h2>{t('my.first')}</h2>
            <p>{t('my.firstDescription')}</p>
            <Button onClick={() => void navigate('/practice')}>{t('my.firstAction')}</Button>
          </>
        )}
      </div>
      <img src={motionPicture[motion?.apparatus ?? 'mat']} alt="" />
    </section>
  )
}
