// What the AI might be up to while it writes a piece; shown scrolling along the bottom of the screen.
const PHRASES = [
  'Composing',
  'Choosing a key',
  'Picking a time signature',
  'Humming a melody',
  'Sketching the left hand',
  'Balancing the phrases',
  'Finding a cadence',
  'Sharpening pencils',
  'Counting beats',
  'Checking every bar adds up',
  'Adding dynamics',
  'Marking the fingering',
  'Tuning up',
  'Polishing the ending',
]

/** A status line that scrolls along the bottom of the screen while a piece is being written. */
export function StatusTicker() {
  const line = PHRASES.map((phrase) => `${phrase}…`).join('   ♪   ')
  return (
    <div className="ticker" role="status" aria-label="Composing your piece">
      <div className="ticker-track" aria-hidden="true">
        {/* Two copies, so the loop joins up seamlessly. */}
        <span>{line}   ♪   </span>
        <span>{line}   ♪   </span>
      </div>
    </div>
  )
}
