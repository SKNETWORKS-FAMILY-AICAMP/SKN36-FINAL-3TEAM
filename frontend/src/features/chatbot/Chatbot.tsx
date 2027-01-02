import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import Button from '../../components/Button'
import Icon from '../../components/Icon'
import Notice from '../../components/Notice'
import { RingRingFace } from '../../components/RingRing/RingRing'
import RingRingScene from '../../components/RingRingScene'
import { useErrorMessage } from '../../components/useErrorMessage'
import { askQuestion, MAX_QUESTION_LENGTH, type ChatAnswer, type ChatContext, type Manual, type MotionLink } from '../../services/api/chat'
import { getErrorCode } from '../../services/api/client'
import styles from './Chatbot.module.css'
import { useVisibleArea } from './useVisibleArea'

type ChatMessage = ChatAnswer & {
  /** 대화에 보여 줄 말. 버튼을 눌렀으면 버튼의 글자 */
  question: string
  /** 서버에 보낸 질문. 동작을 고르면 같은 질문을 다시 보냅니다. */
  sent: string
  manual: Manual
}

const manuals: Manual[] = ['mat', 'reformer']
/** 질문이 어느 교재 이야기인지 알려 주는 말. 스프링, 풋바, 캐리지 같은 기구는 리포머에만 있습니다. */
const manualWords: Record<Manual, RegExp> = {
  mat: /매트|\bmat\b|垫上|垫子/i,
  reformer: /리포머|스프링|롱\s?박스|숏\s?박스|헤드레스트|풋\s?바|캐리지|\breformers?\b|\bsprings?\b|\bfoot\s?bar\b|\bcarriage\b|\b(?:long|short) box\b|\bheadrest\b|器械|核心床|弹簧|脚杠|滑车/i,
}

/** 질문에 한 교재만 드러나면 그 교재, 아니면 회원이 고른 교재 */
function getManual(question: string, selected?: Manual) {
  const named = manuals.filter((name) => manualWords[name].test(question))
  return named.length === 1 ? named[0] : selected
}

/** 서버가 받는 길이와 같습니다. (backend/contents/member_chat.py) */
const HISTORY_TURNS = 3
const HISTORY_ANSWER_LENGTH = 2000
const LISTED_MOTIONS = 70

/** 이어서 묻는 질문을 이해하도록, 같은 교재로 나눈 최근 대화만 보냅니다. */
function getContext(messages: ChatMessage[], manual: Manual): ChatContext {
  const turns = messages.filter((message) => message.manual === manual)
  const current = turns.findLast(({ guide, motionLinks }) => !guide && motionLinks.length > 0)?.motionLinks[0]
  const listed = turns.map(({ choices, motionLinks }) => choices.length > 0 ? choices : motionLinks)
    .findLast((motions) => motions.length > 1)
  return {
    ...(current && { motionId: current.motionId }),
    ...(listed && { listedMotionIds: listed.slice(0, LISTED_MOTIONS).map(({ motionId }) => motionId) }),
    ...(turns.length > 0 && {
      history: turns.slice(-HISTORY_TURNS).map(({ question, answer }) => ({
        question, answer: answer.slice(0, HISTORY_ANSWER_LENGTH),
      })),
    }),
  }
}

/** 목록이 길면 먼저 보여 줄 동작 수 */
const FIRST_MOTIONS = 5

function MotionLinks({ motions, onOpen }: { motions: MotionLink[]; onOpen: () => void }) {
  const { t } = useTranslation()
  const [isExpanded, setIsExpanded] = useState(false)
  const hidden = motions.length - FIRST_MOTIONS
  return (
    <>
      {(isExpanded ? motions : motions.slice(0, FIRST_MOTIONS)).map((motion) => (
        <Link key={motion.motionId} className={styles.motion} to={`/content/${motion.motionId}`} onClick={onOpen}>
          {motion.name}
          <Icon name="chevron" size={20} />
        </Link>
      ))}
      {hidden > 0 && (
        <div className={styles.choices}>
          <button type="button" aria-expanded={isExpanded} onClick={() => setIsExpanded(!isExpanded)}>
            {isExpanded ? t('chat.showLess') : t('chat.showMore', { number: hidden })}
          </button>
        </div>
      )}
    </>
  )
}

/** 모바일에서는 작은 창도 화면을 많이 가립니다. */
function isMobile() {
  return window.matchMedia('(max-width: 599px)').matches
}

/** 키보드가 열리는 입력칸 */
const textFields = "textarea, input:not([type='checkbox'], [type='radio'])"

/** screenKey: 화면을 옮길 때마다 바뀌는 값 */
export default function Chatbot({ screenKey }: { screenKey?: string }) {
  const { t } = useTranslation()
  const getErrorMessage = useErrorMessage()
  const [isOpen, setIsOpen] = useState(false)
  const [manual, setManual] = useState<Manual>()
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [isSending, setIsSending] = useState(false)
  const [errorCode, setErrorCode] = useState('')
  const text = question.trim()
  const characterCount = Array.from(text).length
  const excessCharacters = characterCount - MAX_QUESTION_LENGTH
  const isOverLimit = excessCharacters > 0
  const target = getManual(text, manual)
  const canSend = target !== undefined && characterCount > 0 && !isOverLimit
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
    const panel = panelRef.current
    // 모바일에서는 열자마자 키보드가 화면을 가리지 않도록 입력칸 대신 창에 둡니다.
    const target = isMobile() ? panel : inputRef.current
    target?.focus({ preventScroll: true })

    // 키보드를 쓰는 기기에서 뒤쪽 화면의 입력칸을 누르면, 키보드 위에 뜬 창이 그 칸을 가리지 않게 닫습니다.
    function handleFocus({ target }: FocusEvent) {
      const isOtherField = target instanceof Element && target.matches(textFields) && !panel?.contains(target)
      if (isOtherField && window.matchMedia('(max-width: 599px), (pointer: coarse)').matches) setIsOpen(false)
    }
    document.addEventListener('focusin', handleFocus)
    return () => {
      document.removeEventListener('focusin', handleFocus)
      // 다른 입력칸으로 옮겨 가서 닫혔으면 초점을 가져오지 않습니다.
      const { activeElement } = document
      if (!activeElement?.matches(textFields) || panel?.contains(activeElement)) launcher?.focus({ preventScroll: true })
    }
  }, [isOpen])

  // 뒤로 가기나 뒤쪽의 메뉴로 화면이 바뀌면, 화면을 가리는 챗봇을 닫아 바뀐 화면을 보여 줍니다.
  const [lastScreenKey, setLastScreenKey] = useState(screenKey)
  if (screenKey !== lastScreenKey) {
    setLastScreenKey(screenKey)
    if (isMobile()) setIsOpen(false)
  }

  useVisibleArea(panelRef, isOpen)

  async function send(shown: string, sent: string, target: Manual, chosen: ChatContext = {}) {
    if (sendingRef.current) return false

    sendingRef.current = true
    setManual(target)
    setIsSending(true)
    setErrorCode('')

    try {
      const answer = await askQuestion(sent, target, { ...getContext(messages, target), ...chosen })
      setMessages((previous) => [...previous, { ...answer, question: shown, sent, manual: target }])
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
    if (target && canSend && await send(text, text, target)) setQuestion('')
  }

  function handleLinkClick() {
    if (isMobile()) setIsOpen(false)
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
        <RingRingFace size={46} />
        <span className={styles.mark} aria-hidden="true">?</span>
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
          <h2 id="ringring-chat-title">RingRing AI</h2>
          <button className={styles.close} type="button" aria-label={t('action.close')} onClick={() => setIsOpen(false)}>
            <Icon name="close" />
          </button>
        </div>

        <div className={styles.manuals} role="group" aria-label={t('chat.manual')}>
          {manuals.map((name) => (
            <button key={name} type="button" aria-pressed={manual === name} disabled={isSending}
              onClick={() => setManual(name)}>
              {t(`apparatus.${name}`)}
            </button>
          ))}
        </div>

        <div ref={conversationRef} className={styles.conversation} role="log" aria-label={t('chat.conversation')} tabIndex={0}>
          {messages.length === 0 && !isSending && (
            <div className={styles.welcome}>
              <RingRingScene motion="chat" size={96} />
              <p>{t(manual ? 'chat.hint' : 'chat.chooseManual')}</p>
            </div>
          )}
          {messages.map(({ question, sent, manual: asked, answer, sources, motionLinks, guide, choices, total }, index) => (
            <article key={index} className={styles.message}>
              <p className={`${styles.question} user-text`}>
                <strong className="visually-hidden">{t('chat.you')}</strong>
                {question}
              </p>
              <div className={styles.answer}>
                <strong className={styles.speaker}><RingRingFace size={24} />RingRing AI</strong>
                <p className="user-text">{guide
                  ? t(`chat.${guide === 'motionList' && total === motionLinks.length ? 'motionListAll' : guide}`, { shown: motionLinks.length, total })
                  : answer}</p>
                {guide === 'chooseMotion' && (
                  <div className={styles.choices}>
                    {choices.map((choice) => (
                      <button key={choice.motionId} type="button" disabled={isSending}
                        onClick={() => void send(choice.name, sent, asked, { motionId: choice.motionId })}>
                        {choice.name}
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
                {!guide && motionLinks.length > 0 && <strong className={styles.more}>{t('chat.more')}</strong>}
                <MotionLinks motions={motionLinks} onOpen={handleLinkClick} />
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
