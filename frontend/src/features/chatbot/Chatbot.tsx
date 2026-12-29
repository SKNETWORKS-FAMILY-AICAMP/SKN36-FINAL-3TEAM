import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import { askQuestion, MAX_QUESTION_LENGTH, type ChatAnswer } from '../../services/api/chat'
import { getErrorCode } from '../../services/api/client'
import styles from './Chatbot.module.css'

type ChatMessage = ChatAnswer & { question: string }

/** 모바일에서는 챗봇이 화면 전체를 덮습니다. Chatbot.module.css와 같은 기준 */
function isFullScreen() {
  return window.matchMedia('(max-width: 599px)').matches
}

export default function Chatbot() {
  const [isOpen, setIsOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState('')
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
  }, [isOpen, messages, isSending, error])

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

  async function sendQuestion() {
    if (!canSend || sendingRef.current) return

    sendingRef.current = true
    setIsSending(true)
    setError('')

    try {
      const answer = await askQuestion(text)
      setMessages((previous) => [...previous, { question: text, ...answer }])
      setQuestion('')
    } catch (cause) {
      setError(getErrorCode(cause) === 'TEMPORARILY_UNAVAILABLE'
        ? 'RingRing AI is temporarily unavailable. Please try again later.'
        : 'Could not send your question. Please try again.')
    } finally {
      sendingRef.current = false
      setIsSending(false)
    }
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
        aria-label="Ask AI"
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
          <button className={styles.close} type="button" aria-label="Close" onClick={() => setIsOpen(false)}>
            <span className={styles.backIcon}><Icon name="back" /></span>
            <span className={styles.closeIcon}><Icon name="close" /></span>
          </button>
          <h2 id="ringring-chat-title">RingRing AI</h2>
        </div>

        <div ref={conversationRef} className={styles.conversation} role="log" aria-label="Conversation" tabIndex={0}>
          {messages.length === 0 && !isSending && <p className={styles.hint}>Ask a question about your course materials.</p>}
          {messages.map(({ question, answer, sources, motionLinks }, index) => (
            <article key={index} className={styles.message}>
              <p className={`${styles.question} user-text`}>
                <strong className="visually-hidden">You</strong>
                {question}
              </p>
              <div className={styles.answer}>
                <strong className={styles.speaker}><Icon name="bot" size={20} />RingRing AI</strong>
                <p className="user-text">{answer}</p>
                {sources.length > 0 && (
                  <div className={styles.sources}>
                    <strong>Source</strong>
                    <ul>
                      {sources.map((source, sourceIndex) => <li key={sourceIndex}>{source}</li>)}
                    </ul>
                  </div>
                )}
                {motionLinks.map(({ motionId, name }) => (
                  <Link key={motionId} className={styles.motion} to={`/content/${motionId}`} onClick={handleLinkClick}>
                    {name}
                    <Icon name="chevron" size={20} />
                  </Link>
                ))}
              </div>
            </article>
          ))}
          {isSending && <p className={styles.hint}>Finding an answer…</p>}
          {error && <Notice kind="alert">{error}</Notice>}
        </div>

        <div className={styles.composer}>
          <div className={styles.inputBox}>
            <textarea
              ref={inputRef}
              id="chatbot-question"
              aria-label="Question"
              aria-describedby="chatbot-question-count"
              aria-invalid={isOverLimit}
              rows={1}
              placeholder="Ask a question…"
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
              aria-label="Send"
              disabled={!canSend}
              loading={isSending}
              onClick={() => void sendQuestion()}
            >
              {!isSending && <Icon name="send" />}
            </Button>
          </div>
          <div id="chatbot-question-count" className={`${styles.count} ${isOverLimit ? styles.overLimit : ''}`}>
            {isOverLimit && (
              <p>
                Remove {excessCharacters} {excessCharacters === 1 ? 'character' : 'characters'} to send.
              </p>
            )}
            <span>{`${characterCount} / ${MAX_QUESTION_LENGTH}`}</span>
          </div>
        </div>
      </section>
    </>
  )
}
