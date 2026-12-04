// Scores a performance of a piece from what the microphone heard.
//
// The heard chroma is aligned with the score's by dynamic time warping, which lets the player
// hesitate, speed up or slow down: each moment of the score is matched with the moment it was
// played. From that alignment:
//   - notes: the share of the score's notes heard at the right pitch class (notes not reached
//     count as missed), lowered a little for wrong or extra notes sounding alongside;
//   - timing: how steadily the notes came, against the player's own pulse, and how near the
//     tempo was to the one marked; only beats whose notes were heard earn credit, so notes not
//     reached or wrong count against it too.
// Together they make a raw quality from 0 to 1, which the chosen strictness then bends: a
// performance scoring about 80% on very lenient scores about 20% on expert.
import type { Note } from '../audio/piano'
import { type ChromaFrame, expectedFrames, HOP_SECONDS, isSilent } from './chroma'

export type Strictness = 'very_lenient' | 'lenient' | 'standard' | 'strict' | 'expert'

export const STRICTNESS_LABELS: Record<Strictness, string> = {
  very_lenient: 'Very lenient',
  lenient: 'Lenient',
  standard: 'Standard',
  strict: 'Strict',
  expert: 'Expert',
}

// score = raw ** exponent. Standard shows the raw quality; each step stricter or more lenient
// multiplies or divides the exponent by the same factor, chosen so that the raw quality scoring 80%
// on very lenient (0.549) scores 20% on expert: 0.8 ** (2.686 / 0.372) = 0.2.
const STEP = (Math.log(0.2) / Math.log(0.8)) ** (1 / 4)
export const STRICTNESS_EXPONENTS: Record<Strictness, number> = {
  very_lenient: STEP ** -2,
  lenient: STEP ** -1,
  standard: 1,
  strict: STEP,
  expert: STEP ** 2,
}

export function applyStrictness(raw: number, strictness: Strictness): number {
  return Math.min(1, Math.max(0, raw)) ** STRICTNESS_EXPONENTS[strictness]
}

// How much the notes and the timing each count.
const NOTE_WEIGHT = 0.7
// A note counts as heard when its pitch class is at least this share of the strongest one heard
// while it starts.
const NOTE_PRESENT = 0.5
// The frames after a note starts that are checked for it.
const NOTE_FRAMES = 3
// Timing within this share of a beat of the player's own steady pulse still earns some credit.
const TIMING_TOLERANCE_BEATS = 0.5
// Tempo within this factor of the marked one (in either direction) costs nothing.
const TEMPO_FREE_OCTAVES = 0.25
// Quiet at the end that means the player has finished.
const FINISHED_QUIET_SECONDS = 1.5
const MIN_LEVEL = 0.003

/** What a piece should sound like. */
export interface Expectation {
  notes: readonly Note[]
  frames: ChromaFrame[]
  beatSeconds: number
  /** Seconds, at the marked tempo. */
  duration: number
  /** The last frame with something sounding. */
  lastSounding: number
}

export function expectation(notes: readonly Note[], bpm: number): Expectation {
  const frames = expectedFrames(notes)
  let lastSounding = frames.length - 1
  while (lastSounding > 0 && isSilent(frames[lastSounding]!)) lastSounding--
  return {
    notes,
    frames,
    beatSeconds: 60 / (bpm > 0 ? bpm : 120),
    duration: frames.length * HOP_SECONDS,
    lastSounding,
  }
}

export interface Assessment {
  /** 0 to 1, before strictness. */
  raw: number
  notes: number
  timing: number
  /** The share of the piece's notes reached. */
  coverage: number
}

const NOTHING: Assessment = { raw: 0, notes: 0, timing: 0, coverage: 0 }

/**
 * Treats frames below the room's noise floor as silence: the quietest tenth of the recording,
 * scaled up, but never above a fifth of the loud passages' level.
 */
export function gate(frames: readonly ChromaFrame[]): ChromaFrame[] {
  if (frames.length === 0) return []
  const levels = frames.map((f) => f.energy).sort((a, b) => a - b)
  const at = (share: number) => levels[Math.min(levels.length - 1, Math.floor(share * levels.length))]!
  const threshold = Math.max(MIN_LEVEL, Math.min(at(0.1) * 3, at(0.9) * 0.2))
  return frames.map((f) => (f.energy >= threshold ? f : { ...f, chroma: new Float32Array(12) }))
}

/** The frames from the first sound to the last. */
function trimmed(frames: readonly ChromaFrame[]): ChromaFrame[] {
  const first = frames.findIndex((f) => !isSilent(f))
  if (first < 0) return []
  let last = frames.length - 1
  while (isSilent(frames[last]!)) last--
  return frames.slice(first, last + 1)
}

function cost(a: ChromaFrame, b: ChromaFrame): number {
  const silentA = isSilent(a)
  const silentB = isSilent(b)
  if (silentA || silentB) return silentA && silentB ? 0 : 1
  let dot = 0
  for (let pc = 0; pc < 12; pc++) dot += a.chroma[pc]! * b.chroma[pc]!
  return Math.max(0, 1 - dot)
}

export interface Alignment {
  /** For each expected frame up to `end`, the heard frames matched with it. */
  heardFor: number[][]
  /** The last expected frame reached. */
  end: number
}

/**
 * Dynamic time warping from the start of both, ending wherever in the score the heard frames
 * run out (the player may have stopped early).
 */
export function align(expected: readonly ChromaFrame[], heard: readonly ChromaFrame[]): Alignment {
  const n = expected.length
  const m = heard.length
  const total = new Float32Array(n * m)
  // 0 diagonal, 1 from the previous expected frame, 2 from the previous heard frame.
  const from = new Uint8Array(n * m)
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < m; j++) {
      const c = cost(expected[i]!, heard[j]!)
      if (i === 0 && j === 0) {
        total[0] = c
        continue
      }
      const diagonal = i > 0 && j > 0 ? total[(i - 1) * m + j - 1]! : Infinity
      const up = i > 0 ? total[(i - 1) * m + j]! : Infinity
      const left = j > 0 ? total[i * m + j - 1]! : Infinity
      const best = Math.min(diagonal, up, left)
      from[i * m + j] = best === diagonal ? 0 : best === up ? 1 : 2
      total[i * m + j] = c + best
    }
  }
  // End where the cost per step is least: a player who stopped early ends partway through.
  let end = 0
  let endCost = Infinity
  for (let i = 0; i < n; i++) {
    const perStep = total[i * m + m - 1]! / (i + m)
    if (perStep < endCost) {
      endCost = perStep
      end = i
    }
  }
  const heardFor: number[][] = Array.from({ length: end + 1 }, () => [])
  for (let i = end, j = m - 1; ; ) {
    heardFor[i]!.push(j)
    if (i === 0 && j === 0) break
    const step = from[i * m + j]
    if (step === 0) {
      i--
      j--
    } else if (step === 1) i--
    else j--
  }
  for (const frames of heardFor) frames.reverse()
  return { heardFor, end }
}

/** The mean chroma of some heard frames. */
function meanChroma(frames: readonly ChromaFrame[]): Float32Array {
  const mean = new Float32Array(12)
  for (const frame of frames) for (let pc = 0; pc < 12; pc++) mean[pc]! += frame.chroma[pc]!
  return mean
}

/** Least-squares line through points; the slope is 1 for a single point. */
function fitLine(xs: readonly number[], ys: readonly number[]): { slope: number; intercept: number } {
  const n = xs.length
  const mx = xs.reduce((a, b) => a + b, 0) / n
  const my = ys.reduce((a, b) => a + b, 0) / n
  let sxy = 0
  let sxx = 0
  for (let k = 0; k < n; k++) {
    sxy += (xs[k]! - mx) * (ys[k]! - my)
    sxx += (xs[k]! - mx) ** 2
  }
  const slope = sxx > 0 ? sxy / sxx : 1
  return { slope, intercept: my - slope * mx }
}

/** How well the heard frames play the piece. */
export function assess(piece: Expectation, frames: readonly ChromaFrame[]): Assessment {
  const heard = trimmed(gate(frames))
  if (heard.length === 0 || piece.notes.length === 0) return NOTHING
  const { heardFor, end } = align(piece.frames, heard)
  const frameOf = (time: number) => Math.min(piece.frames.length - 1, Math.round(time / HOP_SECONDS))

  // Notes: is each one's pitch class sounding as it starts?
  let hits = 0
  let reached = 0
  // The frames where a note was heard starting, for timing.
  const heardOnsets = new Set<number>()
  for (const note of piece.notes) {
    const start = frameOf(note.time)
    if (start > end) continue
    reached++
    const span = Math.max(1, Math.min(NOTE_FRAMES, Math.round(note.duration / HOP_SECONDS)))
    const matched = heardFor.slice(start, Math.min(end, start + span - 1) + 1).flat()
    const mean = meanChroma(matched.map((j) => heard[j]!))
    const strongest = Math.max(...mean)
    if (strongest > 0 && mean[note.midi % 12]! >= NOTE_PRESENT * strongest) {
      hits++
      heardOnsets.add(start)
    }
  }
  // Wrong or extra notes: how closely the sound matched the score where the score has notes.
  let similarity = 0
  let sounding = 0
  for (let i = 0; i <= end; i++) {
    if (isSilent(piece.frames[i]!)) continue
    for (const j of heardFor[i]!) {
      similarity += 1 - cost(piece.frames[i]!, heard[j]!)
      sounding++
    }
  }
  const cleanliness = sounding > 0 ? similarity / sounding : 0
  const notes = (hits / piece.notes.length) * (0.75 + 0.25 * cleanliness)

  // Timing: when each chord or note started, against a steady pulse fitted to the playing. Only
  // the starts where the right notes were heard count: wrong notes in time earn no timing credit.
  const onsets = [...new Set(piece.notes.map((n) => frameOf(n.time)))].sort((a, b) => a - b)
  const timedOnsets = onsets.filter((frame) => heardOnsets.has(frame))
  let timing = 0
  if (timedOnsets.length >= 2) {
    const scoreTimes = timedOnsets.map((frame) => frame * HOP_SECONDS)
    // Each heard frame's own time: the browser's timer doesn't keep exactly to HOP_SECONDS.
    const playedTimes = timedOnsets.map((frame) => heard[heardFor[frame]![0]!]!.time)
    const { slope, intercept } = fitLine(scoreTimes, playedTimes)
    // Judged in the player's own beats, so a slower tempo isn't marked down twice.
    const beat = piece.beatSeconds * Math.max(slope, 0.25)
    const steadiness =
      scoreTimes.reduce((sum, t, k) => {
        const off = Math.abs(playedTimes[k]! - (intercept + slope * t))
        return sum + Math.max(0, 1 - off / (TIMING_TOLERANCE_BEATS * beat))
      }, 0) / scoreTimes.length
    const tempoOff = Math.max(0, Math.abs(Math.log2(Math.max(slope, 1e-3))) - TEMPO_FREE_OCTAVES)
    const tempo = Math.min(1, Math.max(0, 1 - 0.5 * tempoOff))
    timing = steadiness * tempo * (timedOnsets.length / onsets.length)
  }

  const raw = NOTE_WEIGHT * notes + (1 - NOTE_WEIGHT) * timing
  return { raw, notes, timing, coverage: reached / piece.notes.length }
}

/** Whether the player has reached the end of the piece and stopped. */
export function isFinished(piece: Expectation, frames: readonly ChromaFrame[]): boolean {
  const gated = gate(frames)
  const quiet = Math.round(FINISHED_QUIET_SECONDS / HOP_SECONDS)
  if (gated.length <= quiet || !gated.slice(-quiet).every(isSilent)) return false
  const heard = trimmed(gated)
  if (heard.length * HOP_SECONDS < 1) return false
  return align(piece.frames, heard).end >= piece.lastSounding - 2
}

/** The longest the app listens for, however slowly the piece is played. */
export function maxListeningSeconds(piece: Expectation): number {
  return Math.max(60, 3 * piece.duration + 15)
}
