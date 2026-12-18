import { useEffect, useState } from 'react'
import { api, type HistoryPoint, type HistoryResponse, type SightReadingResult } from '../api'
import { STRICTNESS_LABELS } from '../listen/score'
import { LineChart } from './LineChart'

interface Props {
  /** The game to open on; by default the first with results. */
  initialGame?: HistoryGame
  onHome: () => void
  onPlay: () => void
  onError: (error: unknown) => void
}

const percent = (v: number) => `${Math.round(v * 100)}%`
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)}s`
const secondsTick = (ms: number) => `${Number((ms / 1000).toFixed(2))}s`
const GRANULARITY_LABEL = { test: 'Test', day: 'Day', week: 'Week' } as const
// Sight-reading scores listed in the table, newest first; the chart shows them all.
const RECENT_SCORES = 20

function periodLabel(point: HistoryPoint): string {
  const date = new Date(point.periodStart)
  if (point.granularity === 'test') return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  const day = date.toLocaleDateString(undefined, { dateStyle: 'medium' })
  return point.granularity === 'week' ? `Week of ${day}` : day
}

/** Tests over time (Name the Note or Name the Key): totals, accuracy and speed charts, and a table. */
function NoteTests({ points }: { points: HistoryPoint[] }) {
  const answered = points.reduce((n, p) => n + p.questionsAnswered, 0)
  const tests = points.reduce((n, p) => n + p.tests, 0)
  const accuracy = points.reduce((n, p) => n + p.accuracy * p.questionsAnswered, 0) / answered
  const averageMs = points.reduce((n, p) => n + p.averageTimeMs * p.questionsAnswered, 0) / answered

  return (
    <>
      <div className="tiles">
        <div className="tile">
          <span className="tile-label">Tests taken</span>
          <span className="tile-value">{tests}</span>
        </div>
        <div className="tile">
          <span className="tile-label">Overall accuracy</span>
          <span className="tile-value">{percent(accuracy)}</span>
        </div>
        <div className="tile">
          <span className="tile-label">Average time</span>
          <span className="tile-value">{seconds(averageMs)}</span>
        </div>
      </div>

      <LineChart
        title="Accuracy over time"
        points={points.map((p) => ({ x: new Date(p.periodStart), y: p.accuracy }))}
        formatY={percent}
        yMax={1}
      />
      <LineChart
        title="Average time to answer over time"
        points={points.map((p) => ({ x: new Date(p.periodStart), y: p.averageTimeMs }))}
        formatY={seconds}
        formatTick={secondsTick}
      />
      <p className="muted small">Older results are combined into daily or weekly averages over time.</p>

      <table className="data">
        <thead>
          <tr>
            <th>When</th>
            <th className="num">Tests</th>
            <th className="num">Accuracy</th>
            <th className="num">Avg time</th>
          </tr>
        </thead>
        <tbody>
          {[...points].reverse().map((p) => (
            <tr key={`${p.granularity}-${p.periodStart}`}>
              <td>
                {periodLabel(p)} <small className="muted">{GRANULARITY_LABEL[p.granularity]}</small>
              </td>
              <td className="num">{p.tests}</td>
              <td className="num">{percent(p.accuracy)}</td>
              <td className="num">{seconds(p.averageTimeMs)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

/** Submitted sight-reading scores: how the user is getting on, over time. */
function SightReadingScores({ results }: { results: SightReadingResult[] }) {
  const average = results.reduce((n, r) => n + r.score, 0) / results.length
  const best = Math.max(...results.map((r) => r.score))

  return (
    <>
      <div className="tiles">
        <div className="tile">
          <span className="tile-label">Pieces scored</span>
          <span className="tile-value">{results.length}</span>
        </div>
        <div className="tile">
          <span className="tile-label">Average score</span>
          <span className="tile-value">{percent(average)}</span>
        </div>
        <div className="tile">
          <span className="tile-label">Best score</span>
          <span className="tile-value">{percent(best)}</span>
        </div>
      </div>

      <LineChart
        title="Sight-reading score over time"
        points={results.map((r) => ({ x: new Date(r.recordedAt), y: r.score }))}
        formatY={percent}
        yMax={1}
      />
      <p className="muted small">Each score is at the strictness chosen when it was played.</p>

      <table className="data">
        <thead>
          <tr>
            <th>When</th>
            <th>Piece</th>
            <th className="num">Score</th>
            <th className="num">Notes</th>
            <th className="num">Timing</th>
          </tr>
        </thead>
        <tbody>
          {results
            .slice(-RECENT_SCORES)
            .reverse()
            .map((r) => (
              <tr key={r.recordedAt}>
                <td>{new Date(r.recordedAt).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</td>
                <td>
                  {r.title ?? 'Untitled'}{' '}
                  <small className="muted">
                    Grade {r.grade} · {STRICTNESS_LABELS[r.strictness]}
                  </small>
                </td>
                <td className="num">{percent(r.score)}</td>
                <td className="num">{percent(r.noteAccuracy)}</td>
                <td className="num">{percent(r.timingAccuracy)}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </>
  )
}

/** The games History can show, one at a time. */
export type HistoryGame = 'notes' | 'keys' | 'sight-reading'

const GAME_LABELS: Record<HistoryGame, string> = {
  notes: 'Name the Note',
  keys: 'Name the Key',
  'sight-reading': 'Sight reading',
}

const EMPTY_MESSAGES: Record<HistoryGame, string> = {
  notes: 'No Name the Note results yet – finish a test and it will show up here.',
  keys: 'No Name the Key results yet – finish a test and it will show up here.',
  'sight-reading': 'No sight-reading scores yet – listen to a piece, then submit its score.',
}

/**
 * Results over time for one game at a time, chosen at the top, so each game's tiles, charts and
 * table fit a phone screen. It opens on `initialGame`, or else the first game with results.
 */
export function History({ initialGame, onHome, onPlay, onError }: Props) {
  const [history, setHistory] = useState<HistoryResponse | null>(null)
  const [chosen, setChosen] = useState<HistoryGame | null>(initialGame ?? null)

  useEffect(() => {
    api.history().then(setHistory, onError)
  }, [onError])

  if (!history) return <p className="muted center">Loading history…</p>

  const { points } = history
  const keyPoints = history.keyPoints ?? []
  const sightReading = history.sightReading ?? []
  const has: Record<HistoryGame, boolean> = {
    notes: points.length > 0,
    keys: keyPoints.length > 0,
    'sight-reading': sightReading.length > 0,
  }

  if (!Object.values(has).some(Boolean)) {
    return (
      <section className="screen stack">
        <h2>Historical results</h2>
        <p className="muted">
          No results yet – finish a test, or submit a score for a sight-reading piece, and it will show up here.
        </p>
        <button type="button" className="primary" onClick={onPlay}>
          Play
        </button>
      </section>
    )
  }

  const games = Object.keys(GAME_LABELS) as HistoryGame[]
  const game = chosen ?? games.find((g) => has[g]) ?? 'notes'

  return (
    <section className="screen history stack">
      <h2>Historical results</h2>
      <fieldset className="segmented history-games">
        <legend className="visually-hidden">Game</legend>
        <div className="segmented-options">
          {games.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="history-game"
                value={value}
                checked={game === value}
                onChange={() => setChosen(value)}
              />
              {GAME_LABELS[value]}
            </label>
          ))}
        </div>
      </fieldset>

      {!has[game] && <p className="muted">{EMPTY_MESSAGES[game]}</p>}
      {game === 'notes' && has.notes && <NoteTests points={points} />}
      {game === 'keys' && has.keys && <NoteTests points={keyPoints} />}
      {game === 'sight-reading' && has['sight-reading'] && <SightReadingScores results={sightReading} />}

      <div className="row center">
        <button type="button" className="primary" onClick={onHome}>
          Return to start
        </button>
      </div>
    </section>
  )
}
