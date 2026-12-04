import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { scoreNotes } from '../audio/scoreNotes'
import { MicrophoneError, unlockAudio } from '../pitch/microphone'
import { Recorder } from './recorder'
import { applyStrictness, assess, type Assessment, type Expectation, expectation, isFinished, maxListeningSeconds, type Strictness } from './score'

export type ListeningState = 'idle' | 'starting' | 'listening' | 'scored' | 'failed'

/** A scored take. */
export interface Take extends Assessment {
  /** 0 to 1, after strictness. */
  score: number
  strictness: Strictness
}

export type SubmitState = 'unsent' | 'sending' | 'sent' | 'failed'

// How often to check whether the player has finished.
const CHECK_INTERVAL_MS = 1000

/**
 * Listens to a piece being played and scores it. `start` (from a tap) drops any previous take and
 * listens to a new one; it stops when the player reaches the end and stops, when `stop` is called
 * (the take is then scored as far as it got), or after maxListeningSeconds. `discard` stops and
 * drops the take without scoring it. `submit` keeps the scored take in the user's workflow.
 */
export function useListening(piece: { name: string; runId: string; musicxml: string }, strictness: Strictness) {
  const [state, setState] = useState<ListeningState>('idle')
  const [take, setTake] = useState<Take | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [submitState, setSubmitState] = useState<SubmitState>('unsent')
  const recorder = useRef<Recorder | null>(null)
  const expected = useRef<Promise<Expectation> | null>(null)
  const checker = useRef<ReturnType<typeof setInterval> | undefined>(undefined)

  const expectationFor = useCallback(() => {
    expected.current ??= scoreNotes(piece.musicxml).then(({ notes, bpm }) => expectation(notes, bpm))
    return expected.current
  }, [piece.musicxml])

  const halt = useCallback(() => {
    clearInterval(checker.current)
    const current = recorder.current
    recorder.current = null
    current?.stop()
    return current
  }, [])

  const score = useCallback(
    async (current: Recorder) => {
      const assessment = assess(await expectationFor(), current.frames)
      setTake({ ...assessment, score: applyStrictness(assessment.raw, strictness), strictness })
      setSubmitState('unsent')
      setState('scored')
    },
    [expectationFor, strictness],
  )

  /** Stops listening and scores what was heard. */
  const stop = useCallback(() => {
    const current = halt()
    if (current) void score(current)
  }, [halt, score])

  /** Stops listening, if it is, and drops the take. */
  const discard = useCallback(() => {
    halt()
    setTake(null)
    setError(null)
    setState('idle')
  }, [halt])

  /** Call from a tap: drops any previous take and listens for a new one. */
  const start = useCallback(() => {
    halt()
    unlockAudio()
    setTake(null)
    setError(null)
    setState('starting')
    const current = new Recorder()
    recorder.current = current
    void Promise.all([current.start(), expectationFor()]).then(
      ([, piece]) => {
        if (recorder.current !== current) return
        setState('listening')
        checker.current = setInterval(() => {
          if (recorder.current !== current) return
          if (current.seconds >= maxListeningSeconds(piece) || isFinished(piece, current.frames)) stop()
        }, CHECK_INTERVAL_MS)
      },
      (e: unknown) => {
        if (recorder.current !== current) return
        halt()
        setError(e instanceof MicrophoneError ? e.message : 'Could not start listening.')
        setState('failed')
      },
    )
  }, [halt, expectationFor, stop])

  const submit = useCallback(async () => {
    if (!take) return
    setSubmitState('sending')
    try {
      await api.submitScore({
        name: piece.name,
        runId: piece.runId,
        score: take.score,
        noteAccuracy: take.notes,
        timingAccuracy: take.timing,
        strictness: take.strictness,
      })
      setSubmitState('sent')
    } catch {
      setSubmitState('failed')
    }
  }, [take, piece.name, piece.runId])

  // Stop listening when the player closes.
  useEffect(() => () => void halt(), [halt])

  return { state, take, error, submitState, start, stop, discard, submit }
}
