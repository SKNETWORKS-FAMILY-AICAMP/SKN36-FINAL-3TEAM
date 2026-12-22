import { useEffect, useRef, useState } from 'react'
import './chatbot.css'

type ChatMessage = {
  text: string
  answer: string
  sources: string[]
}

function readCsrfToken() {
  return document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1]
}

export default function Chatbot() {
  const [isOpen, setIsOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [submittedQuestions, setSubmittedQuestions] = useState<ChatMessage[]>([])
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState('')
  const isOverLimit = question.length > 100
  const excessCharacters = question.length - 100
  const conversationRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const conversation = conversationRef.current
    if (!isOpen || !conversation) return

    conversation.scrollTop = conversation.scrollHeight
  }, [isOpen, submittedQuestions, error])

  async function sendQuestion() {
    const text = question.trim()
    if (!text || isOverLimit || isSending) return

    setError('')
    if (import.meta.env.DEV && text === '근거 없음 테스트') {
      setSubmittedQuestions((previous) => [
        ...previous,
        {
          text,
          answer: 'I couldn’t find an answer in the approved materials. Please check with your instructor.',
          sources: [],
        },
      ])
      setQuestion('')
      return
    }

    setIsSending(true)

    try {
      let token = readCsrfToken()
      if (!token) {
        const health = await fetch('/api/health/')
        if (!health.ok) throw new Error('Could not connect to RingRing AI.')
        token = readCsrfToken()
      }
      if (!token) throw new Error('Could not start a secure request.')

      const response = await fetch('/api/chat/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': token,
        },
        body: JSON.stringify({ question: text }),
      })
      if (!response.ok) throw new Error('Could not send your question.')

      const data: { answer?: unknown; sources?: unknown } = await response.json()
      if (typeof data.answer !== 'string') throw new Error('Invalid chatbot response.')

      const answer = data.answer
      const sources = Array.isArray(data.sources)
        ? data.sources.filter((source): source is string => typeof source === 'string')
        : []

      setSubmittedQuestions((previous) => [...previous, { text, answer, sources }])
      setQuestion('')
    } catch {
      setError('Could not send your question. Please try again.')
    } finally {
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
          {submittedQuestions.map(({ text, answer, sources }, index) => (
            <article key={index}>
              <p><strong>You</strong> {text}</p>
              <p><strong>RingRing AI</strong> {answer}</p>
              {sources.map((source, sourceIndex) => (
                <p key={sourceIndex}><strong>Source</strong> {source}</p>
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
          <span className="chatbot-current-count">{question.length}</span>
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