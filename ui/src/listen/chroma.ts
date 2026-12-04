// What the microphone hears and what the score expects, both as chroma: for each moment, how
// strongly each of the 12 pitch classes (C, C sharp, ... B) sounds, whatever the octave. A piano
// played with both hands sounds many notes at once, which a single-pitch detector can't follow,
// but chroma captures chords as well as single notes and needs no model.
import type { Note } from '../audio/piano'

/** Seconds between frames, heard and expected alike. */
export const HOP_SECONDS = 0.05
/** Samples analysed per frame (about 85 ms at 48 kHz). A power of two, for the FFT. */
export const WINDOW_SIZE = 4096

// Frequencies folded into chroma: from just under the lowest bass notes used (A1) up to where the
// harmonics stop helping.
const MIN_HZ = 50
const MAX_HZ = 4200
// Each pitch class's amplitude is raised to this power (1 would leave it as it is).
const COMPRESSION = 0.6

export interface ChromaFrame {
  /** Seconds from the start. */
  time: number
  /** Root-mean-square level, 0 to 1 (heard frames only; 0 for expected ones). */
  energy: number
  /** Unit length, or all zeros for silence. */
  chroma: Float32Array
}

/** Scales a vector to unit length in place; an all-zero vector stays as it is. */
function normalise(vector: Float32Array): Float32Array {
  let sum = 0
  for (const value of vector) sum += value * value
  const length = Math.sqrt(sum)
  if (length > 0) for (let i = 0; i < vector.length; i++) vector[i]! /= length
  return vector
}

/** In-place radix-2 FFT of a real signal (im starts as zeros). */
function fft(re: Float32Array, im: Float32Array): void {
  const n = re.length
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1
    for (; j & bit; bit >>= 1) j ^= bit
    j ^= bit
    if (i < j) {
      ;[re[i], re[j]] = [re[j]!, re[i]!]
      ;[im[i], im[j]] = [im[j]!, im[i]!]
    }
  }
  for (let size = 2; size <= n; size <<= 1) {
    const step = (-2 * Math.PI) / size
    for (let start = 0; start < n; start += size) {
      for (let k = 0; k < size / 2; k++) {
        const cos = Math.cos(step * k)
        const sin = Math.sin(step * k)
        const a = start + k
        const b = a + size / 2
        const tre = re[b]! * cos - im[b]! * sin
        const tim = re[b]! * sin + im[b]! * cos
        re[b] = re[a]! - tre
        im[b] = im[a]! - tim
        re[a] = re[a]! + tre
        im[a] = im[a]! + tim
      }
    }
  }
}

/** Folds spectra into chroma for one window size and sample rate; reuse it for every frame. */
export class ChromaAnalyser {
  private readonly window: Float32Array
  private readonly pitchClass: Int8Array
  private readonly re: Float32Array
  private readonly im: Float32Array
  private readonly size: number

  constructor(sampleRate: number, size = WINDOW_SIZE) {
    this.size = size
    this.window = Float32Array.from({ length: size }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (size - 1)))
    // Each FFT bin's pitch class, or -1 outside the range used.
    this.pitchClass = Int8Array.from({ length: size / 2 }, (_, bin) => {
      const hz = (bin * sampleRate) / size
      if (hz < MIN_HZ || hz > MAX_HZ) return -1
      const midi = Math.round(69 + 12 * Math.log2(hz / 440))
      return ((midi % 12) + 12) % 12
    })
    this.re = new Float32Array(size)
    this.im = new Float32Array(size)
  }

  /** The chroma and level of `size` samples heard at `time`. */
  frame(samples: Float32Array, time: number): ChromaFrame {
    let sum = 0
    for (let i = 0; i < this.size; i++) {
      const sample = samples[i] ?? 0
      sum += sample * sample
      this.re[i] = sample * this.window[i]!
      this.im[i] = 0
    }
    fft(this.re, this.im)
    // Power per pitch class, so the spectrum's peaks (the notes) count and its background barely does.
    const chroma = new Float32Array(12)
    for (let bin = 1; bin < this.size / 2; bin++) {
      const pc = this.pitchClass[bin]!
      if (pc < 0) continue
      chroma[pc]! += this.re[bin]! ** 2 + this.im[bin]! ** 2
    }
    // Back to amplitude, then gently compressed, so one loud note doesn't drown the rest of a chord.
    for (let pc = 0; pc < 12; pc++) chroma[pc] = chroma[pc]! ** (COMPRESSION / 2)
    return { time, energy: Math.sqrt(sum / this.size), chroma: normalise(chroma) }
  }
}

// A piano note fades as it rings; and its third harmonic (a twelfth up) adds some of the fifth.
const DECAY_SECONDS = 1.5
const FIFTH_WEIGHT = 0.25

/** The chroma the score expects, one frame every HOP_SECONDS from 0 to the end of the last note. */
export function expectedFrames(notes: readonly Note[]): ChromaFrame[] {
  const end = Math.max(0, ...notes.map((n) => n.time + n.duration))
  const frames: ChromaFrame[] = []
  for (let f = 0; f * HOP_SECONDS < end; f++) {
    const time = f * HOP_SECONDS
    const chroma = new Float32Array(12)
    for (const note of notes) {
      if (time < note.time || time >= note.time + note.duration) continue
      const weight = Math.exp(-(time - note.time) / DECAY_SECONDS)
      chroma[note.midi % 12]! += weight
      chroma[(note.midi + 7) % 12]! += weight * FIFTH_WEIGHT
    }
    frames.push({ time, energy: 0, chroma: normalise(chroma) })
  }
  return frames
}

/** Whether a frame has any chroma at all (silence in the score, or below the noise floor). */
export function isSilent(frame: ChromaFrame): boolean {
  return frame.chroma.every((value) => value === 0)
}
