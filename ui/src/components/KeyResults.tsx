import { keysFor, type KeySignatureChoice, type KeyTestResult } from '../api'

interface Props {
  result: KeyTestResult
  /** The test's answer buttons, to name the keys of each signature. */
  choices: KeySignatureChoice[]
  onPlay: () => void
  onHistory: () => void
}

/** The results of a Name the Key test: accuracy, speed, and each key shown and chosen. */
export function KeyResults({ result, choices, onPlay, onHistory }: Props) {
  return (
    <section className="screen results stack">
      <h2>Results: Name the Key</h2>
      <div className="tiles">
        <div className="tile">
          <span className="tile-label">Accuracy</span>
          <span className="tile-value">{Math.round(result.accuracy * 100)}%</span>
        </div>
        <div className="tile">
          <span className="tile-label">Average time</span>
          <span className="tile-value">{(result.averageTimeMs / 1000).toFixed(1)}s</span>
        </div>
      </div>

      <table className="data">
        <thead>
          <tr>
            <th>#</th>
            <th>Key shown</th>
            <th>Your answer</th>
            <th className="num">Time</th>
            <th>
              <span className="visually-hidden">Result</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {result.questions.map((q) => (
            <tr key={q.index}>
              <td>{q.index + 1}</td>
              <td>{keysFor(choices, q.key.fifths)}</td>
              <td>{keysFor(choices, q.answerFifths)}</td>
              <td className="num">{(q.elapsedMs / 1000).toFixed(1)}s</td>
              <td>
                {q.correct ? (
                  <span className="mark good" aria-label="Correct">
                    ✓
                  </span>
                ) : (
                  <span className="mark bad" aria-label="Wrong">
                    ✗
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="row">
        <button type="button" className="primary" onClick={onPlay}>
          Play again
        </button>
        <button type="button" className="secondary" onClick={onHistory}>
          Historical results
        </button>
      </div>
    </section>
  )
}
