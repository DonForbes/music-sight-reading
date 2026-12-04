import { describe, expect, it } from 'vitest'
import type { Note } from '../audio/piano'
import { ChromaAnalyser, type ChromaFrame, HOP_SECONDS, WINDOW_SIZE } from './chroma'
import { applyStrictness, assess, expectation, isFinished, STRICTNESS_EXPONENTS, type Strictness } from './score'

const SAMPLE_RATE = 48000
const BPM = 100
const BEAT = 60 / BPM

/** A little two-handed piece: a scale up and down in the right hand, two-note chords in the left. */
function piece(): Note[] {
  const melody = [60, 62, 64, 65, 67, 69, 71, 72, 72, 71, 69, 67, 65, 64, 62, 60]
  const right = melody.map((midi, k) => ({ midi, time: k * BEAT, duration: BEAT * 0.9, velocity: 0.7 }))
  const left = Array.from({ length: 8 }, (_, k) => [48, 52].map((midi) => ({ midi, time: 2 * k * BEAT, duration: 2 * BEAT * 0.9, velocity: 0.6 })))
  return [...right, ...left.flat()]
}

/** A seeded random number generator, so the tests are repeatable. */
function random(seed: number): () => number {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Piano-like sound for some notes: five harmonics, fading, after `lead` seconds of quiet. */
function synthesise(notes: readonly Note[], lead = 1, tail = 2.5): Float32Array {
  const end = Math.max(...notes.map((n) => n.time + n.duration), 0)
  const signal = new Float32Array(Math.ceil((lead + end + tail) * SAMPLE_RATE))
  const noise = random(7)
  for (let i = 0; i < signal.length; i++) signal[i] = (noise() - 0.5) * 0.002
  for (const note of notes) {
    const hz = 440 * 2 ** ((note.midi - 69) / 12)
    const start = Math.round((lead + note.time) * SAMPLE_RATE)
    const length = Math.round((note.duration + 0.1) * SAMPLE_RATE)
    for (let i = 0; i < length && start + i < signal.length; i++) {
      const t = i / SAMPLE_RATE
      let sample = 0
      for (let h = 1; h <= 5; h++) sample += Math.sin(2 * Math.PI * hz * h * t) / h
      signal[start + i]! += 0.08 * note.velocity * sample * Math.exp(-t / 0.8)
    }
  }
  return signal
}

/** What the microphone would give: a frame every HOP_SECONDS of the latest WINDOW_SIZE samples. */
function listen(signal: Float32Array): ChromaFrame[] {
  const analyser = new ChromaAnalyser(SAMPLE_RATE)
  const window = new Float32Array(WINDOW_SIZE)
  const frames: ChromaFrame[] = []
  for (let f = 0; f * HOP_SECONDS * SAMPLE_RATE < signal.length; f++) {
    const end = Math.round(f * HOP_SECONDS * SAMPLE_RATE)
    window.fill(0)
    const from = Math.max(0, end - WINDOW_SIZE)
    window.set(signal.subarray(from, end), WINDOW_SIZE - (end - from))
    frames.push(analyser.frame(window, f * HOP_SECONDS))
  }
  return frames
}

const expected = expectation(piece(), BPM)
const played = (notes: Note[]) => assess(expected, listen(synthesise(notes)))
const perfect = played(piece())

describe('assess', () => {
  it('scores a note-perfect, steady performance highly', () => {
    expect(perfect.notes).toBeGreaterThan(0.85)
    expect(perfect.timing).toBeGreaterThan(0.85)
    expect(perfect.raw).toBeGreaterThan(0.85)
    expect(perfect.coverage).toBe(1)
  })

  it("doesn't mark down a steady performance a little slower than marked", () => {
    const slower = played(piece().map((n) => ({ ...n, time: n.time * 1.2, duration: n.duration * 1.2 })))
    expect(slower.notes).toBeGreaterThan(0.85)
    expect(slower.timing).toBeGreaterThan(0.8)
  })

  it('marks down uneven timing', () => {
    const jitter = random(3)
    const uneven = played(piece().map((n) => ({ ...n, time: Math.max(0, n.time + (jitter() - 0.5) * 0.7 * BEAT) })))
    expect(uneven.timing).toBeLessThan(perfect.timing - 0.15)
  })

  it('marks down wrong notes', () => {
    // A quarter of the notes a semitone sharp. Chroma can't tell a wrong note from a right one when
    // its pitch class is sounding anyway (here the left hand's E, and the B among its harmonics),
    // so not all of them are caught.
    const wrong = played(piece().map((n, k) => (n.midi >= 60 && k % 2 === 1 ? { ...n, midi: n.midi + 1 } : n)))
    expect(wrong.notes).toBeLessThan(perfect.notes - 0.12)
    expect(wrong.raw).toBeLessThan(perfect.raw - 0.08)
  })

  it('marks down a different piece altogether', () => {
    const other = played(piece().map((n) => ({ ...n, midi: n.midi + 6 })))
    expect(other.notes).toBeLessThan(0.3)
    // Wrong notes, however steady, earn no timing credit.
    expect(other.timing).toBeLessThan(0.3)
    expect(other.raw).toBeLessThan(0.3)
  })

  it('counts the notes not reached when the player stops early', () => {
    const half = played(piece().filter((n) => n.time < 8 * BEAT))
    expect(half.coverage).toBeGreaterThan(0.4)
    expect(half.coverage).toBeLessThan(0.65)
    expect(half.notes).toBeLessThan(0.65)
    expect(half.raw).toBeLessThan(perfect.raw - 0.3)
  })

  it('scores nothing for silence', () => {
    expect(played([]).raw).toBe(0)
  })
})

describe('applyStrictness', () => {
  const order: Strictness[] = ['very_lenient', 'lenient', 'standard', 'strict', 'expert']

  it('turns 90% on very lenient into about 60% on expert', () => {
    const raw = 0.9 ** (1 / STRICTNESS_EXPONENTS.very_lenient)
    expect(applyStrictness(raw, 'very_lenient')).toBeCloseTo(0.9, 6)
    expect(applyStrictness(raw, 'expert')).toBeCloseTo(0.6, 6)
    expect(applyStrictness(raw, 'standard')).toBeCloseTo(raw, 6)
  })

  it('scores lower the stricter it is, and keeps perfect and nothing as they are', () => {
    const scores = order.map((s) => applyStrictness(0.6, s))
    for (let k = 1; k < scores.length; k++) expect(scores[k]).toBeLessThan(scores[k - 1]!)
    for (const s of order) {
      expect(applyStrictness(1, s)).toBe(1)
      expect(applyStrictness(0, s)).toBe(0)
    }
  })
})

describe('isFinished', () => {
  it('knows when the whole piece has been played', () => {
    expect(isFinished(expected, listen(synthesise(piece())))).toBe(true)
  })

  it('waits while the player has stopped partway', () => {
    expect(isFinished(expected, listen(synthesise(piece().filter((n) => n.time < 8 * BEAT))))).toBe(false)
  })

  it('waits while the last notes still ring', () => {
    expect(isFinished(expected, listen(synthesise(piece(), 1, 0.5)))).toBe(false)
  })
})
