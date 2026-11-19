import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  answerLabel,
  keySignatureLabel,
  type Accidental,
  type Answer,
  type Letter,
  type TestResult,
  type TestSession,
} from '../api'
import { GrandStaff } from './GrandStaff'

const LETTERS: Letter[] = ['A', 'B', 'C', 'D', 'E', 'F', 'G']
const FEEDBACK_MS = 1000

interface Props {
  onComplete: (result: TestResult) => void
  onQuit: () => void
  onError: (error: unknown) => void
}

interface Feedback {
  chosen: Answer
  correct: boolean
  correctAnswer: Answer
}

export function Game({ onComplete, onQuit, onError }: Props) {
  const [session, setSession] = useState<TestSession | null>(null)
  const [index, setIndex] = useState(0)
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [busy, setBusy] = useState(false)
  const shownAt = useRef<number | null>(null)
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    let cancelled = false
    api.startTest().then(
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

  const question = session?.questions[index]

  async function choose(answer: Answer) {
    if (!session || !question || feedback || busy || shownAt.current === null) return
    // oxlint-disable-next-line react/purity -- runs in a click handler, not during render
    const elapsedMs = performance.now() - shownAt.current
    setBusy(true)
    try {
      const result = await api.submitAnswer(session.testId, question.index, answer, elapsedMs)
      setFeedback({ chosen: answer, correct: result.correct, correctAnswer: result.correctAnswer })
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
    if (session) await api.abandonTest(session.testId).catch(() => undefined)
    onQuit()
  }

  if (!session || !question) return <p className="muted center">Preparing your test…</p>

  const rows: { accidental: Accidental; symbol: string }[] = [{ accidental: 'natural', symbol: '' }]
  // A key with sharps never asks for flats, and vice versa, so hide the unused row. Accidentals
  // can raise or lower any note, so then both rows are needed.
  const fifths = session.keySignature?.fifths ?? 0
  if (session.includeAccidentals || (session.includeSharps && fifths >= 0)) rows.push({ accidental: 'sharp', symbol: '♯' })
  if (session.includeAccidentals || (session.includeFlats && fifths <= 0)) rows.push({ accidental: 'flat', symbol: '♭' })

  function buttonState(answer: Answer): string {
    if (!feedback) return ''
    const same = (a: Answer) => a.letter === answer.letter && a.accidental === answer.accidental
    if (same(feedback.correctAnswer)) return 'is-correct'
    if (same(feedback.chosen)) return 'is-wrong'
    return ''
  }

  return (
    <section className="game">
      <div className="game-status">
        <span>
          Question {index + 1} of {session.questions.length}
          {session.keySignature && ` · Key: ${keySignatureLabel(session.keySignature)}`}
        </span>
        <span className="stopwatch" aria-label="Time taken">
          {(elapsed / 1000).toFixed(1)}s
        </span>
      </div>

      <div className="paper">
        <GrandStaff note={question.note} keySignature={session.keySignature} onDrawn={startTimer} />
      </div>

      <p className={`feedback ${feedback ? (feedback.correct ? 'good' : 'bad') : ''}`} aria-live="polite">
        {feedback &&
          (feedback.correct ? '✓ Correct!' : `✗ Not quite – it was ${answerLabel(feedback.correctAnswer)}`)}
      </p>

      <div className="answers">
        {rows.map((row) =>
          LETTERS.map((letter) => {
            const answer = { letter, accidental: row.accidental }
            return (
              <button
                key={`${letter}-${row.accidental}`}
                type="button"
                className={`answer ${buttonState(answer)}`}
                disabled={busy || feedback !== null}
                onClick={() => choose(answer)}
              >
                {letter}
                {row.symbol && <sup>{row.symbol}</sup>}
              </button>
            )
          }),
        )}
      </div>

      <button type="button" className="link" onClick={quit}>
        Quit test
      </button>
    </section>
  )
}
