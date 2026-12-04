import { useEffect, useState } from 'react'
import type { Piece, Strictness } from '../api'
import { type PlaybackState, usePlayback } from '../audio/usePlayback'
import { STRICTNESS_LABELS } from '../listen/score'
import { type ListeningState, type SubmitState, useListening } from '../listen/useListening'
import { useWakeLock } from '../useWakeLock'
import { HomeIcon } from './HomeIcon'
import { ScoreView } from './ScoreView'

// Like the exam: half a minute to look through the piece, then the screen flashes to say "play".
const PREPARATION_SECONDS = 30
const FLASH_MS = 1200

// Each state's icon and words; on a narrow screen the button shows only the icon (see .piece-play-text).
const PLAY_LABELS: Record<PlaybackState, { icon: string; text: string }> = {
  idle: { icon: '▶', text: 'Play' },
  loading: { icon: '…', text: 'Loading' },
  playing: { icon: '■', text: 'Stop' },
  failed: { icon: '↻', text: 'Try again' },
}

const LISTEN_LABELS: Record<ListeningState, string> = {
  idle: 'Start Listening',
  starting: 'Starting…',
  listening: 'Listening',
  scored: 'Start Listening',
  failed: 'Start Listening',
}

const SUBMIT_LABELS: Record<SubmitState, string> = {
  unsent: 'Submit',
  sending: 'Saving…',
  sent: 'Saved ✓',
  failed: 'Retry submit',
}

const percent = (value: number) => `${Math.round(value * 100)}%`

type LockableOrientation = ScreenOrientation & {
  lock?: (orientation: 'landscape') => Promise<void>
  unlock?: () => void
}

/**
 * Turns the phone's screen to landscape, so the lines of music are as wide as they can be.
 *
 * Browsers only lock the orientation of a page that is full screen (Android), so this asks for full
 * screen first, which also hides the browser's toolbars. Full screen is only granted straight after
 * a tap, and iPhones offer neither, so either can be refused: the player then just shows a hint to
 * turn the phone sideways (see .rotate-hint). Both are undone when the player closes.
 */
function useLandscape() {
  useEffect(() => {
    const orientation = screen.orientation as LockableOrientation | undefined
    let cancelled = false
    const enter = async () => {
      try {
        if (!document.fullscreenElement) await document.documentElement.requestFullscreen?.({ navigationUI: 'hide' })
        if (!cancelled) await orientation?.lock?.('landscape')
      } catch {
        // Refused: the hint asks the player to turn the phone instead.
      }
    }
    void enter()
    return () => {
      cancelled = true
      try {
        orientation?.unlock?.()
      } catch {
        // Nothing was locked.
      }
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined)
    }
  }, [])
}

interface Props {
  piece: Piece & { musicxml: string }
  // The user's setting for how strictly their playing is scored.
  strictness: Strictness
  onFinished: () => void
  // Back to the signed-in home screen; leaving also undoes full screen and the orientation lock.
  onHome: () => void
}

/**
 * The piece, full screen with the screen kept on, until the player taps Finished.
 *
 * After the half minute to look through it, Start Listening (in the centre) listens to them play
 * it and scores it at their chosen strictness; tapping Listening stops early. The score shows under
 * the bar, with Submit to keep it for their progress chart. Play (left of Finished) plays the piece
 * on the piano: it stops and drops any take, so the app never scores its own playing.
 */
export function PiecePlayer({ piece, strictness, onFinished, onHome }: Props) {
  const [secondsLeft, setSecondsLeft] = useState(PREPARATION_SECONDS)
  const [flashing, setFlashing] = useState(false)
  const playback = usePlayback(piece.musicxml)
  const listening = useListening(piece, strictness)
  useWakeLock(true)
  useLandscape()

  const toggleListening = () => {
    if (listening.state === 'listening') {
      listening.stop()
      return
    }
    playback.stop()
    listening.start()
  }

  const togglePlayback = () => {
    listening.discard()
    playback.toggle()
  }

  useEffect(() => {
    const started = Date.now()
    const timer = setInterval(() => {
      const left = Math.max(0, PREPARATION_SECONDS - Math.floor((Date.now() - started) / 1000))
      setSecondsLeft(left)
      if (left === 0) {
        clearInterval(timer)
        setFlashing(true)
      }
    }, 250)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    if (!flashing) return
    const timer = setTimeout(() => setFlashing(false), FLASH_MS)
    return () => clearTimeout(timer)
  }, [flashing])

  const details = [`Grade ${piece.grade}`, piece.timeSignature, piece.bars && `${piece.bars} bars`].filter(Boolean)

  return (
    <section className="piece-player" aria-label={piece.title ?? 'Sight-reading piece'}>
      {/* The app's title-bar colours; Finished sits in it so the music gets the rest of the screen. */}
      <header className="piece-bar">
        <div className="piece-start">
          <button type="button" className="piece-home" onClick={onHome} aria-label="Home" title="Home">
            <HomeIcon />
          </button>
          <div className="piece-heading">
            <strong>{piece.title ?? 'Sight-reading piece'}</strong>
            <span className="small">{details.join(' · ')}</span>
          </div>
        </div>
        {secondsLeft > 0 ? (
          <span className="piece-countdown" role="status">
            Look through it: {secondsLeft}s
          </span>
        ) : (
          <button
            type="button"
            className={listening.state === 'listening' ? 'piece-listen on' : 'piece-listen'}
            onClick={toggleListening}
            disabled={listening.state === 'starting'}
            aria-pressed={listening.state === 'listening'}
            title={listening.state === 'listening' ? 'Tap to stop and see your score' : 'Play the piece and get a score'}
          >
            {LISTEN_LABELS[listening.state]}
          </button>
        )}
        <div className="piece-actions">
          <button
            type="button"
            className="piece-play"
            onClick={togglePlayback}
            disabled={playback.state === 'loading'}
            aria-label={PLAY_LABELS[playback.state].text}
            title={playback.state === 'failed' ? "The piece couldn't be played: tap to try again" : 'Hear the piece on the piano'}
          >
            <span aria-hidden="true">{PLAY_LABELS[playback.state].icon}</span>
            <span className="piece-play-text" aria-hidden="true">
              {PLAY_LABELS[playback.state].text}
            </span>
          </button>
          <button type="button" className="piece-finished" onClick={onFinished}>
            Finished
          </button>
        </div>
      </header>
      <p className="rotate-hint">Turn your phone sideways for a bigger view</p>
      {listening.state === 'failed' && (
        <p className="listen-result error" role="alert">
          {listening.error}
        </p>
      )}
      {listening.state === 'scored' && listening.take && (
        <div className="listen-result" role="status">
          <span className="listen-score">{percent(listening.take.score)}</span>
          <span className="listen-details small">
            Notes {percent(listening.take.notes)} · Timing {percent(listening.take.timing)} ·{' '}
            {STRICTNESS_LABELS[listening.take.strictness]}
            {listening.take.coverage < 1 && ` · ${percent(listening.take.coverage)} of the piece`}
          </span>
          <button
            type="button"
            className="listen-submit"
            onClick={() => void listening.submit()}
            disabled={listening.submitState === 'sending' || listening.submitState === 'sent'}
          >
            {SUBMIT_LABELS[listening.submitState]}
          </button>
        </div>
      )}
      <ScoreView musicxml={piece.musicxml} />
      {flashing && <div className="piece-flash" aria-hidden="true" />}
    </section>
  )
}
