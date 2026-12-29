import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { askQuestion, MAX_QUESTION_LENGTH, type ChatAnswer } from '../../services/api/chat'
import { getErrorCode } from '../../services/api/client'
import './chatbot.css'

type ChatMessage = ChatAnswer & { question: string }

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
  const conversationRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const conversation = conversationRef.current
    if (!isOpen || !conversation) return

    conversation.scrollTop = conversation.scrollHeight
  }, [isOpen, messages, error])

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

  return (
    <>
      <button
        className="chatbot-launcher"
        type="button"
        aria-expanded={isOpen}
        aria-controls="ringring-chat-panel"
        onClick={() => setIsOpen((wasOpen) => !wasOpen)}
      >
        Ask AI
      </button>

      <section id="ringring-chat-panel" className="chatbot-panel" hidden={!isOpen}>
        <h2>RingRing AI</h2>
        <button type="button" onClick={() => setIsOpen(false)}>
          Close
        </button>
        <div ref={conversationRef} className="chatbot-conversation" role="log" aria-label="Conversation">
          {messages.map(({ question, answer, sources, motionLinks }, index) => (
            <article key={index}>
              <p><strong>You</strong> {question}</p>
              <p><strong>RingRing AI</strong> {answer}</p>
              {sources.map((source, sourceIndex) => (
                <p key={sourceIndex}><strong>Source</strong> {source}</p>
              ))}
              {motionLinks.map(({ motionId, name }) => (
                <p key={motionId}><Link to={`/content/${motionId}`}>{name}</Link></p>
              ))}
            </article>
          ))}
          {error && <p role="alert">{error}</p>}
        </div>
        <textarea
          id="chatbot-question"
          aria-label="Question"
          aria-describedby="chatbot-question-count"
          aria-invalid={isOverLimit}
          rows={2}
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
        <div id="chatbot-question-count">
          <span className="chatbot-current-count">{characterCount}</span>
          {` / ${MAX_QUESTION_LENGTH}`}
          {isOverLimit && (
            <p>
              Remove {excessCharacters} {excessCharacters === 1 ? 'character' : 'characters'} to send.
            </p>
          )}
        </div>
        <button type="button" disabled={!canSend || isSending} onClick={() => void sendQuestion()}>
          {isSending ? 'Sending…' : 'Send'}
        </button>
      </section>
    </>
  )
}
