import { useEffect, useState } from 'react'
import { api, type GameTotals, type Summary } from '../api'

interface Props {
  returningUser: boolean
  hasHistory: boolean
  onPlay: () => void
  onNameTheKey: () => void
  onSightReading: () => void
  onHistory: () => void
  onLogout: () => void
  onError: (error: unknown) => void
}

const days = (n: number) => `${n} ${n === 1 ? 'day' : 'days'}`
const percent = (v: number) => `${Math.round(v * 100)}%`

type Game = 'notes' | 'keys' | 'sight-reading'
const GAMES: Game[] = ['notes', 'keys', 'sight-reading']
const GAME_LABELS: Record<Game, string> = { notes: 'Note', keys: 'Key', 'sight-reading': 'Sight Reading' }

/** Whether a game has anything to show yet. */
function played(summary: Summary, game: Game): boolean {
  if (game === 'notes') return summary.notes.tests > 0
  if (game === 'keys') return summary.keys.tests > 0
  return summary.sightReading.submissions > 0
}

/** Tests taken, accuracy and speed for Name the Note or Name the Key. */
function GameTiles({ totals }: { totals: GameTotals }) {
  return (
    <div className="tiles">
      <div className="tile">
        <span className="tile-label">Tests taken</span>
        <span className="tile-value">{totals.tests}</span>
      </div>
      <div className="tile">
        <span className="tile-label">Average accuracy</span>
        <span className="tile-value">{percent(totals.accuracy)}</span>
      </div>
      <div className="tile">
        <span className="tile-label">Average time</span>
        <span className="tile-value">{(totals.averageTimeMs / 1000).toFixed(1)}s</span>
      </div>
    </div>
  )
}

/**
 * The signed-in home screen. Once any game has results, History shows one game's totals at a time,
 * picked beside its title (Note, Key or Sight Reading; it opens on the first with results), and
 * Streaks counts the days with practice in any of them.
 */
export function Home({ returningUser, hasHistory, onPlay, onNameTheKey, onSightReading, onHistory, onLogout, onError }: Props) {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [chosen, setChosen] = useState<Game | null>(null)
  const game = summary && (chosen ?? GAMES.find((g) => played(summary, g)) ?? null)

  useEffect(() => {
    let cancelled = false
    api.summary().then(
      (s) => !cancelled && setSummary(s),
      (e) => !cancelled && onError(e),
    )
    return () => {
      cancelled = true
    }
  }, [onError])

  return (
    <section className="screen home stack">
      <p className="muted">{returningUser ? 'Welcome back! Ready for another round?' : 'Welcome! Ready to start?'}</p>
      {summary && game && (
        <>
          <fieldset className="tile-group">
            <legend className="history-legend">
              History
              <span className="game-picker" role="group" aria-label="Game">
                {GAMES.map((value, i) => (
                  <span key={value}>
                    {i > 0 && <span aria-hidden="true"> · </span>}
                    <button
                      type="button"
                      className={value === game ? 'game-pick on' : 'game-pick'}
                      aria-pressed={value === game}
                      onClick={() => setChosen(value)}
                    >
                      {GAME_LABELS[value]}
                    </button>
                  </span>
                ))}
              </span>
            </legend>
            {game === 'sight-reading' ? (
              <div className="tiles">
                <div className="tile">
                  <span className="tile-label">Submissions</span>
                  <span className="tile-value">{summary.sightReading.submissions}</span>
                </div>
                <div className="tile">
                  <span className="tile-label">Average score</span>
                  <span className="tile-value">{percent(summary.sightReading.averageScore)}</span>
                </div>
                <div className="tile">
                  <span className="tile-label">Best score</span>
                  <span className="tile-value">{percent(summary.sightReading.bestScore)}</span>
                </div>
              </div>
            ) : (
              <GameTiles totals={game === 'notes' ? summary.notes : summary.keys} />
            )}
          </fieldset>
          <fieldset className="tile-group">
            <legend>Streaks</legend>
            <div className="tiles">
              <div className="tile">
                <span className="tile-label">Current streak</span>
                <span className="tile-value">{days(summary.currentStreak)}</span>
                {summary.currentStreak > 0 && summary.currentStreak === summary.maxStreak && (
                  <span className="tile-badge" role="img" aria-label="Matching your best streak">
                    🎉
                  </span>
                )}
              </div>
              <div className="tile">
                <span className="tile-label">Best streak</span>
                <span className="tile-value">{days(summary.maxStreak)}</span>
              </div>
            </div>
          </fieldset>
        </>
      )}
      <fieldset className="tile-group play-group">
        <legend>Play</legend>
        <button type="button" className="primary big" onClick={onPlay}>
          Name the note
        </button>
        <button type="button" className="primary big" onClick={onNameTheKey}>
          Name the key
        </button>
        <button type="button" className="primary big" onClick={onSightReading}>
          Sight Reading
        </button>
      </fieldset>
      {hasHistory && (
        <button type="button" className="secondary big" onClick={onHistory}>
          Results
        </button>
      )}
      <button type="button" className="link" onClick={onLogout}>
        Sign out
      </button>
    </section>
  )
}
