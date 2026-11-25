import { describe, expect, it } from 'vitest'
import { PitchDetector } from 'pitchy'
import { frequencyToMidi } from './midi'
import { NoteListener, type Frame } from './noteListener'

const FRAME_MS = 16
const hz = (midi: number) => 440 * 2 ** ((midi - 69) / 12)

/** Feeds frames of one pitch at a level, returning any note accepted. */
function play(listener: NoteListener, start: number, ms: number, midi: number | null, rms: number) {
  const accepted: number[] = []
  for (let time = start; time < start + ms; time += FRAME_MS) {
    const frame: Frame = { time, rms, pitch: midi === null ? 0 : hz(midi), clarity: midi === null ? 0.2 : 0.97 }
    const result = listener.push(frame)
    if (result.accepted !== null) accepted.push(result.accepted)
  }
  return accepted
}

describe('NoteListener', () => {
  it('accepts a note struck after arming, once', () => {
    const listener = new NoteListener()
    play(listener, 0, 200, null, 0.002)
    listener.arm()
    expect(play(listener, 200, 400, 60, 0.2)).toEqual([60])
    // Still ringing, and struck again: not armed any more.
    expect(play(listener, 600, 300, 60, 0.05)).toEqual([])
    expect(play(listener, 900, 300, 62, 0.3)).toEqual([])
  })

  it('ignores the previous note ringing on into the next question', () => {
    const listener = new NoteListener()
    play(listener, 0, 100, null, 0.002)
    play(listener, 100, 300, 60, 0.2)
    listener.arm()
    // The tail fades without a new key press: nothing is taken as the answer.
    expect(play(listener, 400, 1500, 60, 0.08)).toEqual([])
    // Pressing the same key again is a new note.
    expect(play(listener, 1900, 300, 60, 0.25)).toEqual([60])
  })

  it('accepts a different key struck over a ringing note', () => {
    const listener = new NoteListener()
    play(listener, 0, 300, 60, 0.05)
    listener.arm()
    expect(play(listener, 300, 300, 64, 0.25)).toEqual([64])
  })

  it('ignores noise and quiet sounds', () => {
    const listener = new NoteListener()
    listener.arm()
    play(listener, 0, 100, null, 0.001)
    expect(play(listener, 100, 400, null, 0.2)).toEqual([])
    expect(play(listener, 500, 400, 60, 0.005)).toEqual([])
  })

  it('waits for the pitch to settle', () => {
    const listener = new NoteListener()
    play(listener, 0, 100, null, 0.001)
    listener.arm()
    // The attack wavers between pitches before settling on the note.
    const accepted = [
      ...play(listener, 100, FRAME_MS, 72, 0.2),
      ...play(listener, 116, FRAME_MS, 60, 0.2),
      ...play(listener, 132, FRAME_MS, 72, 0.2),
      ...play(listener, 148, 300, 60, 0.2),
    ]
    expect(accepted).toEqual([60])
  })
})

describe('pitch detection on piano-like tones', () => {
  const SAMPLE_RATE = 48000
  const WINDOW = 4096

  /** A struck string: decaying harmonics, slightly stretched as on a real piano, with a weak fundamental in the bass. */
  function pianoTone(midi: number): Float32Array {
    const f0 = hz(midi)
    const samples = new Float32Array(WINDOW)
    const inharmonicity = 0.0004
    for (let n = 1; n <= 8; n++) {
      const f = n * f0 * Math.sqrt(1 + inharmonicity * n * n)
      if (f > SAMPLE_RATE / 2) break
      const amplitude = (midi < 48 && n === 1 ? 0.4 : 1) / n
      for (let i = 0; i < WINDOW; i++) {
        const t = i / SAMPLE_RATE
        samples[i]! += amplitude * Math.exp(-t * 3) * Math.sin(2 * Math.PI * f * t + n)
      }
    }
    return samples
  }

  it('finds every note from C2 to B5 in the right octave', () => {
    const detector = PitchDetector.forFloat32Array(WINDOW)
    const wrong: string[] = []
    for (let midi = 36; midi <= 83; midi++) {
      const [pitch, clarity] = detector.findPitch(pianoTone(midi), SAMPLE_RATE)
      if (frequencyToMidi(pitch) !== midi || clarity < 0.9) wrong.push(`${midi}: ${pitch.toFixed(1)} Hz, ${clarity.toFixed(2)}`)
    }
    expect(wrong).toEqual([])
  })
})
