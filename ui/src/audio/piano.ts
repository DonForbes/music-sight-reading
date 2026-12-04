/**
 * A small sampled piano on the Web Audio API, which every browser the app supports has: desktop,
 * Android and iPhone alike.
 *
 * The sound is the Salamander Grand Piano (Alexander Holm, CC-BY 3.0; see public/piano/LICENSE.txt):
 * one sample every six semitones from C2 to C7, about 700 KB in all, served by the app itself. Any
 * other note plays the nearest sample, sped up or slowed down by at most three semitones.
 */

/** The notes sampled, as MIDI note numbers: C and F sharp in each octave, C2 to C7. */
export const SAMPLE_NOTES: readonly number[] = [36, 42, 48, 54, 60, 66, 72, 78, 84, 90, 96]

const NOTE_FILE_NAMES = ['C', 'Cs', 'D', 'Ds', 'E', 'F', 'Fs', 'G', 'Gs', 'A', 'As', 'B'] as const

/** Where a sample is served from, e.g. /piano/Fs4.mp3 for MIDI note 66. */
export function sampleUrl(midi: number): string {
  return `/piano/${NOTE_FILE_NAMES[midi % 12]}${Math.floor(midi / 12) - 1}.mp3`
}

/** The sampled note that plays a MIDI note: the nearest one, the lower when two are as near. */
export function nearestSample(midi: number): number {
  return SAMPLE_NOTES.reduce((best, note) => (Math.abs(note - midi) < Math.abs(best - midi) ? note : best))
}

/** A note to play, in seconds from the start. */
export interface Note {
  midi: number
  time: number
  duration: number
  /** 0 to 1. */
  velocity: number
}

export type Piano = ReadonlyMap<number, AudioBuffer>

// Decoded once: an AudioBuffer can be played in any AudioContext.
let samples: Promise<Piano> | null = null

/** Downloads and decodes the samples, the first time only (the service worker then caches them). */
export function loadPiano(context: BaseAudioContext): Promise<Piano> {
  samples ??= Promise.all(
    SAMPLE_NOTES.map(async (note) => {
      const response = await fetch(sampleUrl(note))
      if (!response.ok) throw new Error(`The piano sound couldn't be loaded (${response.status}).`)
      return [note, await context.decodeAudioData(await response.arrayBuffer())] as const
    }),
  ).then(
    (decoded) => new Map(decoded),
    (error: unknown) => {
      samples = null // Try again next time.
      throw error
    },
  )
  return samples
}

// How long a note takes to fade once its key is released, in seconds (the time constant, and when
// it is stopped).
const RELEASE = 0.12
const STOP_AFTER_RELEASE = 0.8
// Leaves headroom for chords, so they don't distort.
const MASTER_GAIN = 0.5

/**
 * Plays the notes from the context's time `start`, and returns when the last of them has faded.
 * Closing the context stops them all.
 */
export function playNotes(context: AudioContext, piano: Piano, notes: readonly Note[], start: number): number {
  const master = context.createGain()
  master.gain.value = MASTER_GAIN
  master.connect(context.destination)
  let end = start
  for (const note of notes) {
    const sampled = nearestSample(note.midi)
    const buffer = piano.get(sampled)
    if (!buffer) continue
    const source = context.createBufferSource()
    source.buffer = buffer
    source.playbackRate.value = 2 ** ((note.midi - sampled) / 12)
    const gain = context.createGain()
    const on = start + note.time
    const off = on + Math.max(note.duration, 0.05)
    gain.gain.setValueAtTime(Math.max(0.05, note.velocity), on)
    gain.gain.setTargetAtTime(0, off, RELEASE)
    source.connect(gain).connect(master)
    source.start(on)
    source.stop(off + STOP_AFTER_RELEASE)
    end = Math.max(end, off + STOP_AFTER_RELEASE)
  }
  return end
}

/**
 * Gets audio going from a tap. Browsers only allow sound that a tap or click starts, so this must be
 * called straight from the event handler, before anything is awaited. On an iPhone it also asks for
 * the "playback" audio session where Safari offers it, so the piece is heard with the ring/silent
 * switch on silent, as other music players are.
 */
export function startAudio(context: AudioContext): void {
  const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession
  if (session) session.type = 'playback'
  // Older iPhones only unlock audio once something has played within the tap: one silent sample.
  const silence = context.createBufferSource()
  silence.buffer = context.createBuffer(1, 1, context.sampleRate)
  silence.connect(context.destination)
  silence.start()
  void context.resume()
}
