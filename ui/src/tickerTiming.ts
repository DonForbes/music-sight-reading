/** How fast the status phrases scroll, in pixels per second, whatever their length. */
export const TICKER_SPEED = 70

export interface TickerTiming {
  /** How long the phrase takes to cross: from just off the right edge to just off the left. */
  durationMs: number
  /** When the next phrase starts: as this one's left end reaches the left edge and it begins to leave. */
  nextAfterMs: number
}

/**
 * Times one phrase of the status ticker. It enters at the right edge and leaves at the left, at a
 * steady speed. The next phrase starts the moment this one starts to scroll off, so the two overlap
 * only while this one's tail is leaving: there are never more than two on screen.
 */
export function tickerTiming(containerWidth: number, phraseWidth: number, speed = TICKER_SPEED): TickerTiming {
  return {
    durationMs: ((containerWidth + phraseWidth) / speed) * 1000,
    nextAfterMs: (containerWidth / speed) * 1000,
  }
}
