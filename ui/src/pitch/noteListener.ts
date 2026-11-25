// Decides when a note has been played, from a stream of pitch-detector frames.
//
// A piano note rings for seconds as it fades, so a steady pitch alone isn't enough: the tail of
// the previous answer would be taken as the next one. A note only counts after an onset (a jump in
// loudness) that comes after the listener was armed for the current question, and once its pitch
// has held steady for a moment. One note is accepted per arming.
import { HIGHEST_MIDI, LOWEST_MIDI, frequencyToMidi } from './midi'

export interface Frame {
  /** Milliseconds, from any monotonic clock. */
  time: number
  /** Root-mean-square level of the samples, 0 to 1. */
  rms: number
  /** Detected fundamental in Hz. */
  pitch: number
  /** How clearly periodic the samples were, 0 to 1. */
  clarity: number
}

export interface ListenerOptions {
  /** Quietest level treated as playing rather than room noise. */
  minRms: number
  /** An onset is the level rising by this factor over the quietest of the last `onsetLookbackMs`. */
  onsetRatio: number
  onsetLookbackMs: number
  minClarity: number
  /** How long one pitch must hold before it is accepted. */
  stableMs: number
  /** How long after an onset to wait for a steady pitch before giving up until the next one. */
  onsetWindowMs: number
}

export const DEFAULT_OPTIONS: ListenerOptions = {
  minRms: 0.01,
  onsetRatio: 2,
  onsetLookbackMs: 150,
  minClarity: 0.9,
  stableMs: 60,
  onsetWindowMs: 700,
}

export interface FrameResult {
  /** The clearly heard pitch in this frame, for display; null when nothing clear is sounding. */
  heard: number | null
  /** Set on the one frame where a played note is accepted. */
  accepted: number | null
}

export class NoteListener {
  private readonly options: ListenerOptions
  private readonly recent: Frame[] = []
  private armed = false
  private onsetAt: number | null = null
  private candidate: { midi: number; since: number } | null = null

  constructor(options: Partial<ListenerOptions> = {}) {
    this.options = { ...DEFAULT_OPTIONS, ...options }
  }

  /** Accept the next note that starts from now on. */
  arm(): void {
    this.armed = true
    this.onsetAt = null
    this.candidate = null
  }

  disarm(): void {
    this.armed = false
    this.onsetAt = null
    this.candidate = null
  }

  push(frame: Frame): FrameResult {
    const { minRms, onsetRatio, onsetLookbackMs, minClarity, stableMs, onsetWindowMs } = this.options
    const loud = frame.rms >= minRms
    const midi = frame.pitch > 0 ? frequencyToMidi(frame.pitch) : null
    const heard =
      loud && frame.clarity >= minClarity && midi !== null && midi >= LOWEST_MIDI && midi <= HIGHEST_MIDI
        ? midi
        : null

    while (this.recent.length > 0 && this.recent[0]!.time < frame.time - onsetLookbackMs) this.recent.shift()
    const quietest = Math.min(...this.recent.map((f) => f.rms))
    const onset = loud && this.recent.length > 0 && frame.rms >= quietest * onsetRatio
    this.recent.push(frame)

    if (!this.armed) return { heard, accepted: null }
    if (onset && (this.onsetAt === null || this.candidate === null)) {
      // A fresh key press: start (or restart) looking for its pitch.
      this.onsetAt = frame.time
      this.candidate = null
    }
    if (this.onsetAt === null) return { heard, accepted: null }
    if (frame.time - this.onsetAt > onsetWindowMs) {
      this.onsetAt = null
      this.candidate = null
      return { heard, accepted: null }
    }

    if (heard === null) {
      this.candidate = null
    } else if (this.candidate?.midi !== heard) {
      this.candidate = { midi: heard, since: frame.time }
    } else if (frame.time - this.candidate.since >= stableMs) {
      this.disarm()
      return { heard, accepted: heard }
    }
    return { heard, accepted: null }
  }
}
