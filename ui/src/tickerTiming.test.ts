import { describe, expect, it } from 'vitest'
import { TICKER_SPEED, tickerTiming } from './tickerTiming'

/** Runs a ticker of phrases with these widths and returns when each is on screen, in ms. */
function schedule(containerWidth: number, widths: number[]) {
  let start = 0
  return widths.map((width) => {
    const timing = tickerTiming(containerWidth, width)
    const shown = { start, end: start + timing.durationMs, width }
    start += timing.nextAfterMs
    return shown
  })
}

describe('tickerTiming', () => {
  it('crosses at a steady speed whatever the length of the phrase', () => {
    const short = tickerTiming(390, 100)
    const long = tickerTiming(390, 250)
    expect(short.durationMs).toBeCloseTo(((390 + 100) / TICKER_SPEED) * 1000)
    expect(long.durationMs - short.durationMs).toBeCloseTo((150 / TICKER_SPEED) * 1000)
  })

  it('starts the next phrase as this one starts to scroll off', () => {
    // After nextAfterMs, the phrase has moved the container's width: its left end is at the left edge.
    const { nextAfterMs } = tickerTiming(390, 120)
    expect((nextAfterMs / 1000) * TICKER_SPEED).toBeCloseTo(390)
  })

  it('never shows more than two phrases, and overlaps them only while one leaves', () => {
    for (const containerWidth of [320, 390, 844, 1280]) {
      const shown = schedule(containerWidth, [110, 240, 90, 300, 180, 150])
      for (let t = 0; t < shown[shown.length - 1]!.end; t += 50) {
        const onScreen = shown.filter((s) => s.start <= t && t < s.end)
        expect(onScreen.length).toBeLessThanOrEqual(2)
      }
      for (let i = 1; i < shown.length; i++) {
        const overlap = shown[i - 1]!.end - shown[i]!.start
        // Exactly as long as the outgoing phrase takes to move its own width off the screen.
        expect(overlap).toBeCloseTo((shown[i - 1]!.width / TICKER_SPEED) * 1000)
      }
    }
  })
})
