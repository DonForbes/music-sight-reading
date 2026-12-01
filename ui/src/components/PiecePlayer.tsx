import { useEffect, useState } from 'react'
import type { Piece } from '../api'
import { useWakeLock } from '../useWakeLock'
import { ScoreView } from './ScoreView'

// Like the exam: half a minute to look through the piece, then the screen flashes to say "play".
const PREPARATION_SECONDS = 30
const FLASH_MS = 1200

type LockableOrientation = ScreenOrientation & {
  lock?: (orientation: 'portrait') => Promise<void>
  unlock?: () => void
}

/**
 * Asks for portrait. Browsers only allow this in some cases (an installed app, or full screen on
 * Android) and refuse it elsewhere, which is fine: the layout is made for portrait anyway.
 */
function usePortrait() {
  useEffect(() => {
    const orientation = screen.orientation as LockableOrientation | undefined
    orientation?.lock?.('portrait').catch(() => undefined)
    return () => {
      try {
        orientation?.unlock?.()
      } catch {
        // Nothing was locked.
      }
    }
  }, [])
}

interface Props {
  piece: Piece & { musicxml: string }
  onFinished: () => void
}

/** The piece, full screen with the screen kept on, until the player taps Finished. */
export function PiecePlayer({ piece, onFinished }: Props) {
  const [secondsLeft, setSecondsLeft] = useState(PREPARATION_SECONDS)
  const [flashing, setFlashing] = useState(false)
  useWakeLock(true)
  usePortrait()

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
      <header className="piece-bar">
        <div className="piece-heading">
          <strong>{piece.title ?? 'Sight-reading piece'}</strong>
          <span className="muted small">{details.join(' · ')}</span>
        </div>
        <span className={secondsLeft > 0 ? 'piece-countdown' : 'piece-countdown go'} role="status">
          {secondsLeft > 0 ? `Look through it: ${secondsLeft}s` : 'Play!'}
        </span>
      </header>
      <ScoreView musicxml={piece.musicxml} />
      <button type="button" className="primary big piece-finished" onClick={onFinished}>
        Finished
      </button>
      {flashing && <div className="piece-flash" aria-hidden="true" />}
    </section>
  )
}
