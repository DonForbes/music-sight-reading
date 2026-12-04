import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Piece, type Strictness, type Tune } from '../api'
import { PiecePlayer } from './PiecePlayer'
import { StatusTicker } from './StatusTicker'

// How often to ask whether a piece being composed is ready. Each check is a call from the API to the
// composer, so it isn't more frequent than it needs to be.
const POLL_MS = 5000

type ReadyPiece = Piece & { musicxml: string }
type Mode = { name: 'pick' } | { name: 'composing'; piece: Piece } | { name: 'playing'; piece: ReadyPiece }

const isReady = (piece: Piece): piece is ReadyPiece => piece.status === 'ready' && piece.musicxml !== null

const shownOn = (tune: Tune) =>
  new Date(tune.shownAt ?? tune.createdAt).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

interface Props {
  grade: number
  // How strictly the user's playing is scored.
  strictness: Strictness
  onHome: () => void
  onError: (error: unknown) => void
}

/** Pick a piece played in the last 7 days or a new one; a new one may have to be composed first. Each
 * time a piece opens to play, it is kept for another 7 days and moves to the top of the list. */
export function SightReading({ grade, strictness, onHome, onError }: Props) {
  const [tunes, setTunes] = useState<Tune[] | null>(null)
  const [mode, setMode] = useState<Mode>({ name: 'pick' })
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Sign-in problems go to the app; anything else about a piece is shown here.
  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onError(e)
      else setMessage(e instanceof Error ? e.message : 'Something went wrong')
      setMode({ name: 'pick' })
    },
    [onError],
  )

  const loadTunes = useCallback(() => {
    api.tunes().then(setTunes, fail)
  }, [fail])

  useEffect(loadTunes, [loadTunes])

  const show = useCallback(
    (piece: Piece) => {
      if (isReady(piece)) setMode({ name: 'playing', piece })
      else if (piece.status === 'composing') setMode({ name: 'composing', piece })
      else if (piece.status === 'expired') fail(new Error('That piece has expired: pieces are kept for 7 days after they were last played.'))
      else fail(new Error(`That piece couldn't be written${piece.error ? `: ${piece.error}` : '.'}`))
    },
    [fail],
  )

  const open = async (load: () => Promise<Piece>) => {
    setBusy(true)
    setMessage(null)
    try {
      show(await load())
    } catch (e) {
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  // While composing, poll until the piece is ready or has failed.
  const composing = mode.name === 'composing' ? mode.piece : null
  useEffect(() => {
    if (composing === null) return
    let cancelled = false
    const timer = setInterval(() => {
      api.openTune(composing).then(
        (piece) => !cancelled && piece.status !== 'composing' && show(piece),
        (e) => !cancelled && fail(e),
      )
    }, POLL_MS)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [composing, show, fail])

  if (mode.name === 'playing') {
    return (
      <PiecePlayer
        piece={mode.piece}
        strictness={strictness}
        onHome={onHome}
        onFinished={() => {
          setMode({ name: 'pick' })
          loadTunes()
        }}
      />
    )
  }

  if (mode.name === 'composing') {
    return (
      <section className="screen stack composing">
        <h2>Writing a new piece</h2>
        <p className="muted">
          There wasn't a grade {mode.piece.grade} piece you haven't seen, so a new one is being composed for you. This
          usually takes a minute or two; it will open as soon as it's ready.
        </p>
        <button type="button" className="secondary big" onClick={onHome}>
          Back to home
        </button>
        <StatusTicker />
      </section>
    )
  }

  return (
    <section className="screen stack sight-reading">
      <h2>Sight reading</h2>
      <p className="muted">
        You get 30 seconds to look through a piece, then the screen flashes: play it through, and tap Finished.
      </p>
      {message && (
        <p className="error" role="alert">
          {message}
        </p>
      )}
      <button type="button" className="primary big" disabled={busy} onClick={() => open(api.newTune)}>
        {busy ? 'Finding a piece…' : `New grade ${grade} piece`}
      </button>
      {tunes && tunes.length > 0 && (
        <fieldset className="tile-group">
          <legend>Played in the last 7 days</legend>
          <ul className="tune-list">
            {tunes.map((tune) => (
              <li key={`${tune.name}-${tune.runId}`}>
                <button
                  type="button"
                  className="tune"
                  disabled={busy || tune.status === 'expired'}
                  onClick={() => open(() => api.openTune(tune))}
                >
                  <span className="tune-title">{tune.title ?? (tune.status === 'composing' ? 'Being composed' : 'Untitled')}</span>
                  <span className="muted small">
                    {[`Grade ${tune.grade}`, tune.timeSignature, shownOn(tune), tune.status === 'expired' && 'expired']
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      <button type="button" className="link" onClick={onHome}>
        Back to home
      </button>
    </section>
  )
}
