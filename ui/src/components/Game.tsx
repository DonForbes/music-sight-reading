import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  answerLabel,
  answerText,
  keySignatureLabel,
  noteLabel,
  type Accidental,
  type Answer,
  type Letter,
  type TestResult,
  type TestSession,
} from '../api'
import { Microphone, unlockAudio } from '../pitch/microphone'
import { playedAnswer, spellMidi } from '../pitch/midi'
import { useNoteListener } from '../pitch/useNoteListener'
import { useWakeLock } from '../useWakeLock'
import { GrandStaff } from './GrandStaff'

const LETTERS: Letter[] = ['A', 'B', 'C', 'D', 'E', 'F', 'G']
const FEEDBACK_MS = 1250
// Whether to answer by playing is a choice for this device (it depends on its microphone), so it
// is kept here rather than in the account's settings.
const LISTEN_KEY = 'sight-reading-listen'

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
  const [listening, setListening] = useState(() => Microphone.supported && localStorage.getItem(LISTEN_KEY) === 'on')
  const question = session?.questions[index]
  // Spell heard notes with flats in flat keys and for flat notes, otherwise with sharps.
  const preferFlats = (session?.keySignature?.fifths ?? 0) < 0 || question?.note.accidental === 'flat'
  // Phones would otherwise dim and lock mid-test while the player looks at the music.
  useWakeLock(true)
  const listen = useNoteListener(listening, (midi) => {
    if (question) void choose(playedAnswer(midi, question.note, preferFlats))
  })

  function toggleListening() {
    // Must happen inside the click, before the microphone permission prompt, or Firefox and
    // Safari keep the audio suspended.
    if (!listening) unlockAudio()
    localStorage.setItem(LISTEN_KEY, listening ? 'off' : 'on')
    setListening(!listening)
  }

  // Don't keep asking for a microphone that was refused or is missing.
  useEffect(() => {
    if (listen.status === 'error') localStorage.setItem(LISTEN_KEY, 'off')
  }, [listen.status])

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
  const { arm, disarm } = listen
  const startTimer = useCallback(() => {
    if (shownAt.current !== null) return
    shownAt.current = performance.now()
    setElapsed(0)
    arm()
  }, [arm])

  async function choose(answer: Answer) {
    if (!session || !question || feedback || busy || shownAt.current === null) return
    // oxlint-disable-next-line react/purity -- runs in a click handler, not during render
    const elapsedMs = performance.now() - shownAt.current
    disarm()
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

  function wrongMessage({ chosen, correctAnswer }: Feedback): string {
    if (chosen.playedMidi == null) return `✗ Not quite – it was ${answerLabel(correctAnswer)}`
    // Played notes have an octave, so name the written one too.
    return `✗ You played ${answerText(chosen)} – it was ${noteLabel(question!.note)}`
  }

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
          {index + 1} of {session.questions.length}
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
          {feedback && (feedback.correct ? '✓ Correct!' : wrongMessage(feedback))}
      </p>

      {Microphone.supported && (
        <div className="listen">
          <button
            type="button"
            className={`secondary listen-toggle ${listening ? 'on' : ''}`}
            aria-pressed={listening}
            onClick={toggleListening}
          >
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path
                fill="currentColor"
                d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"
              />
            </svg>
            {listening ? 'Listening' : 'Answer by playing'}
          </button>
          {listen.status === 'starting' && <span className="muted small">Starting the microphone…</span>}
          {listen.status === 'suspended' && (
            <button type="button" className="primary" onClick={listen.resume}>
              Tap to start listening
            </button>
          )}
          {listen.status === 'listening' && (
            <>
              <span className="level" aria-hidden="true">
                <span style={{ width: `${Math.round(listen.level * 100)}%` }} />
              </span>
              <span className="heard" aria-live="off">
                Heard: {listen.heard === null ? '–' : answerText({ ...spellMidi(listen.heard, preferFlats), playedMidi: listen.heard })}
              </span>
            </>
          )}
          {listen.error && <span className="error small">{listen.error}</span>}
        </div>
      )}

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
