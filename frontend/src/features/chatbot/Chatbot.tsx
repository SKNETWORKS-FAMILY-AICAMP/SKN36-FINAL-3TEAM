import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import { useErrorMessage } from '../../components/useErrorMessage'
import { askQuestion, MAX_QUESTION_LENGTH, type ChatAnswer, type ChatContext, type MotionLink } from '../../services/api/chat'
import { getErrorCode } from '../../services/api/client'
import styles from './Chatbot.module.css'
import { useVisibleArea } from './useVisibleArea'

type ChatMessage = ChatAnswer & {
  /** 대화에 보여 줄 말. 버튼을 눌렀으면 버튼의 글자 */
  question: string
  /** 서버에 보낸 질문. 동작을 고르면 같은 질문을 다시 보냅니다. */
  sent: string
  context: ChatContext
}

const topics = ['start', 'movement', 'caution', 'mistake', 'cue', 'setup'] as const

/** 이어서 묻는 질문이면 앞의 대화에서 필요한 것만 보냅니다. 대화 전체는 보내지 않습니다. */
function getContext(messages: ChatMessage[]): ChatContext {
  const last = messages.at(-1)
  if (last?.guide === 'askMotion') return { previousQuestion: last.sent }
  if (last?.guide === 'chooseTopic') return { motionId: last.choices[0]?.motionId }
  const answered = messages.findLast(({ guide }) => !guide)
  return answered?.motionLinks.length === 1 ? { motionId: answered.motionLinks[0].motionId } : {}
}

/** 모바일에서는 챗봇이 화면 전체를 덮습니다. Chatbot.module.css와 같은 기준 */
function isFullScreen() {
  return window.matchMedia('(max-width: 599px)').matches
}

export default function Chatbot() {
  const { t } = useTranslation()
  const getErrorMessage = useErrorMessage()
  const [isOpen, setIsOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [isSending, setIsSending] = useState(false)
  const [errorCode, setErrorCode] = useState('')
  const text = question.trim()
  const characterCount = Array.from(text).length
  const excessCharacters = characterCount - MAX_QUESTION_LENGTH
  const isOverLimit = excessCharacters > 0
  const canSend = characterCount > 0 && !isOverLimit
  const sendingRef = useRef(false)
  const launcherRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const conversationRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const conversation = conversationRef.current
    if (!isOpen || !conversation) return

    conversation.scrollTop = conversation.scrollHeight
  }, [isOpen, messages, isSending, errorCode])

  useEffect(() => {
    if (!isOpen) return

    const launcher = launcherRef.current
    // 모바일에서는 열자마자 키보드가 화면을 가리지 않도록 입력칸 대신 창에 둡니다.
    const target = isFullScreen() ? panelRef.current : inputRef.current
    target?.focus({ preventScroll: true })

    // 뒤로 가기로 화면이 바뀌면, 화면을 덮고 있는 챗봇을 닫아 바뀐 화면을 보여 줍니다.
    function handleBack() {
      if (isFullScreen()) setIsOpen(false)
    }
    window.addEventListener('popstate', handleBack)
    return () => {
      window.removeEventListener('popstate', handleBack)
      launcher?.focus({ preventScroll: true })
    }
  }, [isOpen])

  useVisibleArea(panelRef, isOpen)

  async function send(shown: string, sent: string, context: ChatContext) {
    if (sendingRef.current) return false

    sendingRef.current = true
    setIsSending(true)
    setErrorCode('')

    try {
      const answer = await askQuestion(sent, context)
      setMessages((previous) => [...previous, { ...answer, question: shown, sent, context }])
      return true
    } catch (cause) {
      setErrorCode(getErrorCode(cause))
      return false
    } finally {
      sendingRef.current = false
      setIsSending(false)
    }
  }

  async function sendQuestion() {
    if (canSend && await send(text, text, getContext(messages))) setQuestion('')
  }

  function getMotionLabel({ name, apparatus }: MotionLink) {
    return apparatus ? `${name} (${t(`apparatus.${apparatus}`)})` : name
  }

  function handleLinkClick() {
    if (isFullScreen()) setIsOpen(false)
  }

  return (
    <>
      <button
        ref={launcherRef}
        className={styles.launcher}
        type="button"
        aria-label={t('chat.open')}
        aria-expanded={isOpen}
        aria-controls="ringring-chat-panel"
        onClick={() => setIsOpen((wasOpen) => !wasOpen)}
      >
        <Icon name="bot" />
      </button>

      <section
        ref={panelRef}
        id="ringring-chat-panel"
        className={styles.panel}
        aria-labelledby="ringring-chat-title"
        tabIndex={-1}
        hidden={!isOpen}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && !event.nativeEvent.isComposing) setIsOpen(false)
        }}
      >
        <div className={styles.header}>
          <button className={styles.close} type="button" aria-label={t('action.close')} onClick={() => setIsOpen(false)}>
            <span className={styles.backIcon}><Icon name="back" /></span>
            <span className={styles.closeIcon}><Icon name="close" /></span>
          </button>
          <h2 id="ringring-chat-title">RingRing AI</h2>
        </div>

        <div ref={conversationRef} className={styles.conversation} role="log" aria-label={t('chat.conversation')} tabIndex={0}>
          {messages.length === 0 && !isSending && <p className={styles.hint}>{t('chat.hint')}</p>}
          {messages.map(({ question, sent, context, answer, sources, motionLinks, guide, choices, total }, index) => (
            <article key={index} className={styles.message}>
              <p className={`${styles.question} user-text`}>
                <strong className="visually-hidden">{t('chat.you')}</strong>
                {question}
              </p>
              <div className={styles.answer}>
                <strong className={styles.speaker}><Icon name="bot" size={20} />RingRing AI</strong>
                <p className="user-text">{guide ? t(`chat.${guide}`, { shown: motionLinks.length, total }) : answer}</p>
                {guide === 'chooseTopic' && choices[0] && (
                  <div className={styles.choices}>
                    {topics.map((topic) => (
                      <button key={topic} type="button" disabled={isSending} onClick={() => {
                        const label = t(`chat.topic.${topic}`)
                        void send(`${choices[0].name} · ${label}`, label, { motionId: choices[0].motionId })
                      }}>
                        {t(`chat.topic.${topic}`)}
                      </button>
                    ))}
                  </div>
                )}
                {(guide === 'chooseMotion' || guide === 'didYouMean') && (
                  <div className={styles.choices}>
                    {choices.map((choice) => (
                      <button key={choice.motionId} type="button" disabled={isSending}
                        onClick={() => void send(getMotionLabel(choice), sent, { ...context, motionId: choice.motionId })}>
                        {getMotionLabel(choice)}
                      </button>
                    ))}
                  </div>
                )}
                {sources.length > 0 && (
                  <div className={styles.sources}>
                    <strong>{t('chat.source')}</strong>
                    <ul>
                      {sources.map((source, sourceIndex) => <li key={sourceIndex}>{source}</li>)}
                    </ul>
                  </div>
                )}
                {motionLinks.map((motion) => (
                  <Link key={motion.motionId} className={styles.motion} to={`/content/${motion.motionId}`}
                    onClick={handleLinkClick}>
                    {motion.name}
                    <Icon name="chevron" size={20} />
                  </Link>
                ))}
              </div>
            </article>
          ))}
          {isSending && <p className={styles.hint}>{t('chat.sending')}</p>}
          {errorCode && <Notice kind="alert">{getErrorMessage(errorCode)}</Notice>}
        </div>

        <div className={styles.composer}>
          <div className={styles.inputBox}>
            <textarea
              ref={inputRef}
              id="chatbot-question"
              aria-label={t('chat.question')}
              aria-describedby="chatbot-question-count"
              aria-invalid={isOverLimit}
              rows={1}
              placeholder={t('chat.placeholder')}
              value={question}
              readOnly={isSending}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return

                event.preventDefault()
                void sendQuestion()
              }}
            />
            <Button
              className={styles.send}
              aria-label={t('chat.send')}
              disabled={!canSend}
              loading={isSending}
              onClick={() => void sendQuestion()}
            >
              {!isSending && <Icon name="send" />}
            </Button>
          </div>
          <div id="chatbot-question-count" className={`${styles.count} ${isOverLimit ? styles.overLimit : ''}`}>
            {isOverLimit && <p>{t('chat.overLimit', { count: excessCharacters })}</p>}
            <span>{`${characterCount} / ${MAX_QUESTION_LENGTH}`}</span>
          </div>
        </div>
      </section>
    </>
  )
}
