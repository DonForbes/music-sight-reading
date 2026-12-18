import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  keySignatureLabel,
  signatureLabel,
  signatureSymbol,
  type KeySignatureChoice,
  type KeyTestResult,
  type KeyTestSession,
} from '../api'
import { useWakeLock } from '../useWakeLock'
import { GrandStaff } from './GrandStaff'

const FEEDBACK_MS = 1250

interface Props {
  onComplete: (result: KeyTestResult) => void
  onQuit: () => void
  onError: (error: unknown) => void
}

interface Feedback {
  chosen: number
  correct: boolean
  correctFifths: number
}

/** The keys a signature is at the player's grade, e.g. "G major · E minor". */
function choiceKeys(choice: KeySignatureChoice): string {
  return choice.keys.map(keySignatureLabel).join(' · ')
}

/**
 * Name the Key: a grand staff shows a key signature, and the player taps it among the signatures of
 * their grade and below. Each button names the keys that share the signature (a major key and its
 * relative minor look the same), so the signature itself is the answer.
 */
export function KeyGame({ onComplete, onQuit, onError }: Props) {
  const [session, setSession] = useState<KeyTestSession | null>(null)
  const [index, setIndex] = useState(0)
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [busy, setBusy] = useState(false)
  const shownAt = useRef<number | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const question = session?.questions[index]
  useWakeLock(true)

  useEffect(() => {
    let cancelled = false
    api.startKeyTest().then(
      (s) => !cancelled && setSession(s),
      (e) => !cancelled && onError(e),
    )
    return () => {
      cancelled = true
    }
  }, [onError])

  // Tick a visible stopwatch while the current question is unanswered.
  useEffect(() => {
    if (feedback) return
    const timer = setInterval(() => {
      if (shownAt.current !== null) setElapsed(performance.now() - shownAt.current)
    }, 100)
    return () => clearInterval(timer)
  }, [feedback, index])

  // Redraws on resize must not restart the clock, so only start it for a new question.
  const startTimer = useCallback(() => {
    if (shownAt.current !== null) return
    shownAt.current = performance.now()
    setElapsed(0)
  }, [])

  async function choose(fifths: number) {
    if (!session || !question || feedback || busy || shownAt.current === null) return
    // oxlint-disable-next-line react/purity -- runs in a click handler, not during render
    const elapsedMs = performance.now() - shownAt.current
    setBusy(true)
    try {
      const result = await api.submitKeyAnswer(session.testId, question.index, fifths, elapsedMs)
      setFeedback({ chosen: fifths, correct: result.correct, correctFifths: result.correctFifths })
      setTimeout(() => {
        if (result.testComplete && result.result) {
          onComplete(result.result)
          return
        }
        shownAt.current = null
        setFeedback(null)
        setIndex((i) => i + 1)
      }, FEEDBACK_MS)
    } catch (e) {
      onError(e)
    } finally {
      setBusy(false)
    }
  }

  async function quit() {
    if (session) await api.abandonKeyTest(session.testId).catch(() => undefined)
    onQuit()
  }

  if (!session || !question) return <p className="muted center">Preparing your test…</p>

  function message({ correct, correctFifths }: Feedback): string {
    const right = session!.choices.find((c) => c.fifths === correctFifths)
    const keys = right ? choiceKeys(right) : keySignatureLabel(question!.key)
    return correct ? `✓ Correct! ${keys}` : `✗ Not quite – ${signatureLabel(correctFifths).toLowerCase()}: ${keys}`
  }

  function buttonState(fifths: number): string {
    if (!feedback) return ''
    if (fifths === feedback.correctFifths) return 'is-correct'
    if (fifths === feedback.chosen) return 'is-wrong'
    return ''
  }

  return (
    <section className="game">
      <div className="game-status">
        <span>
          {index + 1} of {session.questions.length} · Name the key
        </span>
        <span className="stopwatch" aria-label="Time taken">
          {(elapsed / 1000).toFixed(1)}s
        </span>
      </div>

      <div className="paper">
        <GrandStaff keySignature={question.key} onDrawn={startTimer} />
      </div>

      <p className={`feedback ${feedback ? (feedback.correct ? 'good' : 'bad') : ''}`} aria-live="polite">
        {feedback && message(feedback)}
      </p>

      <div className="key-answers">
        {session.choices.map((choice) => (
          <button
            key={choice.fifths}
            type="button"
            className={`answer key-answer ${buttonState(choice.fifths)}`}
            disabled={busy || feedback !== null}
            aria-label={`${signatureLabel(choice.fifths)}: ${choiceKeys(choice)}`}
            onClick={() => choose(choice.fifths)}
          >
            <span className="key-answer-signature">{signatureSymbol(choice.fifths)}</span>
            <span className="key-answer-keys">{choiceKeys(choice)}</span>
          </button>
        ))}
      </div>

      <button type="button" className="link" onClick={quit}>
        Quit test
      </button>
    </section>
  )
}
