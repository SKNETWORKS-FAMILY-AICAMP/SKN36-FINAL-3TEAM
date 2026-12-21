import { useEffect, useRef, useState } from 'react'
import './chatbot.css'

export default function Chatbot() {
  const [isOpen, setIsOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [submittedQuestions, setSubmittedQuestions] = useState<
    { text: string; noSource: boolean }[]
  >([])
  const isOverLimit = question.length > 100
  const excessCharacters = question.length - 100
  const conversationRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const conversation = conversationRef.current
    if (!isOpen || !conversation) return

    conversation.scrollTop = conversation.scrollHeight
  }, [isOpen, submittedQuestions])

  function sendQuestion() {
    const text = question.trim()
    if (!text || isOverLimit) return

    setSubmittedQuestions((previousQuestions) => [
      ...previousQuestions,
      { text, noSource: import.meta.env.DEV && text === '근거 없음 테스트' },
    ])
    setQuestion('')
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
          {submittedQuestions.map(({ text, noSource }, index) => (
            <article key={index}>
              <p><strong>You</strong> {text}</p>
              {noSource ? (
                <p>
                  <strong>RingRing AI</strong> I couldn’t find an answer in the approved
                  materials. Please check with your instructor.
                </p>
              ) : (
                <>
                  <p><strong>RingRing AI</strong> The answer will appear here.</p>
                  <p><strong>Source</strong> Textbook title, edition, and page will appear here.</p>
                </>
              )}
            </article>
          ))}
        </div>
        <textarea
          id="chatbot-question"
          aria-label="Question"
          aria-describedby="chatbot-question-count"
          aria-invalid={isOverLimit}
          rows={2}
          placeholder="Ask a question…"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return

            event.preventDefault()
            sendQuestion()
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
        <button type="button" disabled={!question.trim() || isOverLimit} onClick={sendQuestion}>
          Send
        </button>

      </section>
    </>
  )
}