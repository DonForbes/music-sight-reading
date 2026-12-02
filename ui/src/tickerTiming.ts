/** How fast the status phrases scroll, in pixels per second, whatever their length. */
export const TICKER_SPEED = 70
/** The least space between one phrase's end and the start of the next, in pixels. */
export const TICKER_GAP = 48

export interface TickerTiming {
  /** How long the phrase takes to cross: from just off the right edge to just off the left. */
  durationMs: number
  /** When the next phrase starts: as this one reaches the middle of the screen. */
  nextAfterMs: number
}

/**
 * Times one phrase of the status ticker. It enters at the right edge and leaves at the left, at a
 * steady speed. The next phrase starts as this one's left end reaches the middle of the screen, so
 * a couple are usually on screen at once; a phrase longer than half the screen holds the next one
 * back until there is a TICKER_GAP behind it, so phrases never run into each other.
 */
export function tickerTiming(containerWidth: number, phraseWidth: number, speed = TICKER_SPEED): TickerTiming {
  const travelBeforeNext = Math.max(containerWidth / 2, phraseWidth + TICKER_GAP)
  return {
    durationMs: ((containerWidth + phraseWidth) / speed) * 1000,
    nextAfterMs: (travelBeforeNext / speed) * 1000,
  }
}
