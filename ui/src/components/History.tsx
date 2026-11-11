import { useEffect, useState } from 'react'
import { api, type HistoryPoint } from '../api'
import { LineChart } from './LineChart'

interface Props {
  userId: string
  onHome: () => void
  onPlay: () => void
  onError: (error: unknown) => void
}

const percent = (v: number) => `${Math.round(v * 100)}%`
const seconds = (ms: number) => `${(ms / 1000).toFixed(1)}s`
const secondsTick = (ms: number) => `${Number((ms / 1000).toFixed(2))}s`
const GRANULARITY_LABEL = { test: 'Test', day: 'Day', week: 'Week' } as const

function periodLabel(point: HistoryPoint): string {
  const date = new Date(point.periodStart)
  if (point.granularity === 'test') return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  const day = date.toLocaleDateString(undefined, { dateStyle: 'medium' })
  return point.granularity === 'week' ? `Week of ${day}` : day
}

export function History({ userId, onHome, onPlay, onError }: Props) {
  const [points, setPoints] = useState<HistoryPoint[] | null>(null)

  useEffect(() => {
    api.history(userId).then((h) => setPoints(h.points), onError)
  }, [userId, onError])

  if (!points) return <p className="muted center">Loading history…</p>

  if (points.length === 0) {
    return (
      <section className="screen stack">
        <h2>Historical results</h2>
        <p className="muted">No results yet – finish a test and it will show up here.</p>
        <button type="button" className="primary" onClick={onPlay}>
          Play
        </button>
      </section>
    )
  }

  const answered = points.reduce((n, p) => n + p.questionsAnswered, 0)
  const tests = points.reduce((n, p) => n + p.tests, 0)
  const accuracy = points.reduce((n, p) => n + p.accuracy * p.questionsAnswered, 0) / answered
  const averageMs = points.reduce((n, p) => n + p.averageTimeMs * p.questionsAnswered, 0) / answered

  return (
    <section className="screen history stack">
      <h2>Historical results</h2>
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

      <div className="row">
        <button type="button" className="primary" onClick={onHome}>
          Return to start
        </button>
      </div>
    </section>
  )
}
