import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import Button from '../../components/Button'
import { motionPicture } from '../../components/motionPicture'
import type { Motion } from '../../types/content'
import type { Dashboard } from '../../types/practice'
import styles from './ResumeCard.module.css'

/** 이어서 하기. 연습한 적이 없으면 첫 연습을 안내합니다. */
export default function ResumeCard({ resume, motions }: { resume: Dashboard['resume']; motions: Motion[] }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  // TODO(PENDING): 이어서 할 동작이 없어졌으면 첫 연습 안내를 표시. 처리 방법이 확정되면 맞춰서 수정
  const motion = motions.find(({ motionId }) => motionId === resume?.motionId)

  return (
    <section className={styles.card}>
      <div className={styles.text}>
        {resume && motion ? (
          <>
            <p className={styles.label}>{t('my.resume')}</p>
            <h2>{motion.name}</h2>
            <p>{t(`apparatus.${motion.apparatus}`)} · {t(`level.${resume.level}`)}</p>
            <Button
              onClick={() =>
                void navigate(`/practice/record/${encodeURIComponent(motion.motionId)}?level=${resume.level}`)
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
