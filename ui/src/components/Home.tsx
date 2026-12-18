import { useEffect, useState } from 'react'
import { api, type Summary } from '../api'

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

export function Home({ returningUser, hasHistory, onPlay, onNameTheKey, onSightReading, onHistory, onLogout, onError }: Props) {
  const [summary, setSummary] = useState<Summary | null>(null)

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
      {summary && summary.tests > 0 && (
        <>
          <fieldset className="tile-group">
            <legend>History</legend>
            <div className="tiles">
              <div className="tile">
                <span className="tile-label">Tests taken</span>
                <span className="tile-value">{summary.tests}</span>
              </div>
              <div className="tile">
                <span className="tile-label">Average accuracy</span>
                <span className="tile-value">{Math.round(summary.accuracy * 100)}%</span>
              </div>
              <div className="tile">
                <span className="tile-label">Average time</span>
                <span className="tile-value">{(summary.averageTimeMs / 1000).toFixed(1)}s</span>
              </div>
            </div>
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
      <button type="button" className="primary big" onClick={onPlay}>
        Name the note
      </button>
      <button type="button" className="primary big" onClick={onNameTheKey}>
        Name the key
      </button>
      <button type="button" className="primary big" onClick={onSightReading}>
        Sight Reading
      </button>
      {hasHistory && (
        <button type="button" className="secondary big" onClick={onHistory}>
          Historical results summary
        </button>
      )}
      <button type="button" className="link" onClick={onLogout}>
        Sign out
      </button>
    </section>
  )
}
