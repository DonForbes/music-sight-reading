import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { tickerTiming } from '../tickerTiming'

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

// With reduced motion, the phrases change in place this often instead of scrolling.
const STILL_PHRASE_MS = 3000

const phraseText = (index: number) => `${PHRASES[index % PHRASES.length]}…`

interface ScrollingPhraseProps {
  index: number
  onLeaving: () => void
  onGone: () => void
}

/** One phrase crossing the ticker from right to left; it calls onLeaving as it starts to scroll off. */
function ScrollingPhrase({ index, onLeaving, onGone }: ScrollingPhraseProps) {
  const ref = useRef<HTMLSpanElement>(null)
  // The latest callbacks, so the animation below runs once per phrase: restarting it would make it jump.
  const callbacks = useRef({ onLeaving, onGone })
  useLayoutEffect(() => {
    callbacks.current = { onLeaving, onGone }
  })

  useLayoutEffect(() => {
    const phrase = ref.current
    const container = phrase?.parentElement
    if (!phrase || !container) return
    const from = container.clientWidth
    const width = phrase.offsetWidth
    const { durationMs, nextAfterMs } = tickerTiming(from, width)
    const animation = phrase.animate([{ transform: `translateX(${from}px)` }, { transform: `translateX(${-width}px)` }], {
      duration: durationMs,
      easing: 'linear',
      fill: 'both',
    })
    const leaving = setTimeout(() => callbacks.current.onLeaving(), nextAfterMs)
    animation.finished.then(
      () => callbacks.current.onGone(),
      () => undefined, // Cancelled: the ticker has gone.
    )
    return () => {
      clearTimeout(leaving)
      animation.cancel()
    }
  }, [])

  return (
    <span ref={ref} className="ticker-phrase">
      {phraseText(index)}
    </span>
  )
}

function useReducedMotion(): boolean {
  const query = '(prefers-reduced-motion: reduce)'
  const [reduced, setReduced] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const media = window.matchMedia(query)
    const update = () => setReduced(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  return reduced
}

/**
 * A status line along the bottom of the screen while a piece is composed. Phrases cross it one at a
 * time; the next starts as the last begins to scroll off, so two at most are ever on screen.
 */
export function StatusTicker() {
  const reducedMotion = useReducedMotion()
  // Each entry is a phrase number (cycling through PHRASES), which is also its React key.
  const [onScreen, setOnScreen] = useState<number[]>([0])
  const [stillIndex, setStillIndex] = useState(0)

  useEffect(() => {
    if (!reducedMotion) return
    const timer = setInterval(() => setStillIndex((i) => i + 1), STILL_PHRASE_MS)
    return () => clearInterval(timer)
  }, [reducedMotion])

  return (
    <div className="ticker" role="status" aria-label="Composing your piece">
      {reducedMotion ? (
        <span className="ticker-still">{phraseText(stillIndex)}</span>
      ) : (
        onScreen.map((index) => (
          <ScrollingPhrase
            key={index}
            index={index}
            onLeaving={() => setOnScreen((shown) => [...shown, index + 1])}
            onGone={() => setOnScreen((shown) => shown.filter((i) => i !== index))}
          />
        ))
      )}
    </div>
  )
}
