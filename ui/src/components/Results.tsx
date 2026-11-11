import { answerLabel, noteLabel, type TestResult } from '../api'

interface Props {
  result: TestResult
  onHome: () => void
  onHistory: () => void
}

export function Results({ result, onHome, onHistory }: Props) {
  return (
    <section className="screen results stack">
      <h2>Results</h2>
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
            <th>Correct note</th>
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
              <td>
                {noteLabel(q.note)} <small className="muted">{q.note.clef}</small>
              </td>
              <td>{answerLabel(q.answer)}</td>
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
        <button type="button" className="primary" onClick={onHome}>
          Return to start
        </button>
        <button type="button" className="secondary" onClick={onHistory}>
          Historical results
        </button>
      </div>
    </section>
  )
}
