import { useEffect, useState } from 'react'
import { api, type HistoryPoint, type HistoryResponse, type SightReadingResult } from '../api'
import { STRICTNESS_LABELS } from '../listen/score'
import { LineChart } from './LineChart'

interface Props {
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

export function History({ onHome, onPlay, onError }: Props) {
  const [history, setHistory] = useState<HistoryResponse | null>(null)

  useEffect(() => {
    api.history().then(setHistory, onError)
  }, [onError])

  if (!history) return <p className="muted center">Loading history…</p>

  const { points } = history
  const sightReading = history.sightReading ?? []

  if (points.length === 0 && sightReading.length === 0) {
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

  return (
    <section className="screen history stack">
      <h2>Historical results</h2>
      {points.length > 0 && (
        <>
          <h3>Note tests</h3>
          <NoteTests points={points} />
        </>
      )}
      {sightReading.length > 0 && (
        <>
          <h3>Sight reading</h3>
          <SightReadingScores results={sightReading} />
        </>
      )}

      <div className="row">
        <button type="button" className="primary" onClick={onHome}>
          Return to start
        </button>
      </div>
    </section>
  )
}
