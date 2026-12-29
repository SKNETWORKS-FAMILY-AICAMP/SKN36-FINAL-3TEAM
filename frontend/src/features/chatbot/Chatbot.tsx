import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { getErrorCode, request } from '../../services/api/client'
import './chatbot.css'

type MotionLink = { motionId: string; name: string }

type ChatMessage = {
  text: string
  answer: string
  sources: string[]
  motionLinks: MotionLink[]
}

export default function Chatbot() {
  const [isOpen, setIsOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [submittedQuestions, setSubmittedQuestions] = useState<ChatMessage[]>([])
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState('')
  const characterCount = Array.from(question.trim()).length
  const isOverLimit = characterCount > 100
  const excessCharacters = characterCount - 100
  const sendingRef = useRef(false)
  const conversationRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const conversation = conversationRef.current
    if (!isOpen || !conversation) return

    conversation.scrollTop = conversation.scrollHeight
  }, [isOpen, submittedQuestions, error])

  async function sendQuestion() {
    const text = question.trim()
    if (!text || isOverLimit || sendingRef.current) return

    sendingRef.current = true
    setIsSending(true)
    setError('')

    try {
      const data = await request<{ answer?: unknown; sources?: unknown; motionLinks?: unknown }>('POST', '/chat', { question: text })
      if (typeof data.answer !== 'string') throw new Error('Invalid chatbot response.')

      const answer = data.answer
      const sources = Array.isArray(data.sources)
        ? data.sources.filter((source): source is string => typeof source === 'string')
        : []

      const motionLinks = Array.isArray(data.motionLinks)
        ? data.motionLinks.filter((link): link is MotionLink =>
          typeof link?.motionId === 'string'
          && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(link.motionId)
          && link.motionId.length <= 64
          && typeof link.name === 'string' && link.name.trim().length > 0)
        : []

      setSubmittedQuestions((previous) => [...previous, { text, answer, sources, motionLinks }])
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
          {submittedQuestions.map(({ text, answer, sources, motionLinks }, index) => (
            <article key={index}>
              <p><strong>You</strong> {text}</p>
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
          {' / 100'}
          {isOverLimit && (
            <p>
              Remove {excessCharacters} {excessCharacters === 1 ? 'character' : 'characters'} to send.
            </p>
          )}
        </div>
        <button type="button" disabled={!question.trim() || isOverLimit || isSending} onClick={() => void sendQuestion()}>
          {isSending ? 'Sending…' : 'Send'}
        </button>

      </section>
    </>
  )
}
