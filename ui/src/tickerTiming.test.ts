import { describe, expect, it } from 'vitest'
import { TICKER_GAP, TICKER_SPEED, tickerTiming } from './tickerTiming'

interface Shown {
  start: number
  end: number
  width: number
}

/** Runs a ticker of phrases with these widths and returns when each is on screen, in ms. */
function schedule(containerWidth: number, widths: number[]): Shown[] {
  let start = 0
  return widths.map((width) => {
    const timing = tickerTiming(containerWidth, width)
    const shown = { start, end: start + timing.durationMs, width }
    start += timing.nextAfterMs
    return shown
  })
}

/** Where a phrase's left end is at time t: it starts just off the right edge and moves left. */
const leftEdge = (containerWidth: number, shown: Shown, t: number) =>
  containerWidth - ((t - shown.start) / 1000) * TICKER_SPEED

const WIDTHS = [110, 240, 90, 300, 180, 150, 520, 95]

describe('tickerTiming', () => {
  it('crosses at a steady speed whatever the length of the phrase', () => {
    const short = tickerTiming(390, 100)
    const long = tickerTiming(390, 250)
    expect(short.durationMs).toBeCloseTo(((390 + 100) / TICKER_SPEED) * 1000)
    expect(long.durationMs - short.durationMs).toBeCloseTo((150 / TICKER_SPEED) * 1000)
  })

  it('starts the next phrase as this one reaches the middle of the screen', () => {
    const { nextAfterMs } = tickerTiming(844, 150)
    expect((nextAfterMs / 1000) * TICKER_SPEED).toBeCloseTo(844 / 2)
  })

  it('holds the next phrase back behind one longer than half the screen', () => {
    const { nextAfterMs } = tickerTiming(390, 300)
    expect((nextAfterMs / 1000) * TICKER_SPEED).toBeCloseTo(300 + TICKER_GAP)
  })

  it('keeps a couple of phrases on screen without them ever running into each other', () => {
    for (const containerWidth of [320, 390, 844, 1280]) {
      const shown = schedule(containerWidth, WIDTHS)
      let sawTwo = false
      for (let t = 0; t < shown[shown.length - 1]!.end; t += 20) {
        const onScreen = shown.filter((s) => s.start <= t && t < s.end)
        expect(onScreen.length).toBeLessThanOrEqual(3)
        if (onScreen.length >= 2) sawTwo = true
        // Each phrase's start stays at least the gap behind the end of the one before it.
        for (let i = 1; i < onScreen.length; i++) {
          const ahead = onScreen[i - 1]!
          const behind = onScreen[i]!
          expect(leftEdge(containerWidth, behind, t)).toBeGreaterThanOrEqual(
            leftEdge(containerWidth, ahead, t) + ahead.width + TICKER_GAP - 0.01,
          )
        }
      }
      expect(sawTwo).toBe(true)
    }
  })
})
