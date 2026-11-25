// Pitch arithmetic shared by the microphone listener and the answer labels. MIDI note numbers
// count semitones with middle C (C4) as 60 and A4 (440 Hz) as 69, matching the backend's midi_for.
import type { Accidental, Answer, Letter, Note } from '../api'

/** The piano's range, A0 to C8; the backend refuses played notes outside it. */
export const LOWEST_MIDI = 21
export const HIGHEST_MIDI = 108

const SEMITONES: Record<Letter, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 }
const ALTERATION: Record<Accidental, number> = { natural: 0, sharp: 1, flat: -1 }
const SHARP_NAMES: [Letter, Accidental][] = [
  ['C', 'natural'], ['C', 'sharp'], ['D', 'natural'], ['D', 'sharp'], ['E', 'natural'], ['F', 'natural'],
  ['F', 'sharp'], ['G', 'natural'], ['G', 'sharp'], ['A', 'natural'], ['A', 'sharp'], ['B', 'natural'],
]
const FLAT_NAMES: [Letter, Accidental][] = [
  ['C', 'natural'], ['D', 'flat'], ['D', 'natural'], ['E', 'flat'], ['E', 'natural'], ['F', 'natural'],
  ['G', 'flat'], ['G', 'natural'], ['A', 'flat'], ['A', 'natural'], ['B', 'flat'], ['B', 'natural'],
]

/** The nearest semitone to a frequency in Hz, so a piano up to half a semitone out of tune still works. */
export function frequencyToMidi(hz: number): number {
  return Math.round(69 + 12 * Math.log2(hz / 440))
}

/** The written note's MIDI number: B♯4 is C5 (72) and C♭4 is B3 (59). */
export function midiForNote(note: Pick<Note, 'letter' | 'accidental' | 'octave'>): number {
  return 12 * (note.octave + 1) + SEMITONES[note.letter] + ALTERATION[note.accidental]
}

/** The octave a spelled pitch is written in, e.g. 4 for C♭ played as MIDI 59 (C♭4), 3 for B3. */
export function octaveOf(letter: Letter, accidental: Accidental, midi: number): number {
  return (midi - SEMITONES[letter] - ALTERATION[accidental]) / 12 - 1
}

/** Spells a MIDI number with sharps, or with flats when `preferFlats`. */
export function spellMidi(midi: number, preferFlats = false): Answer & { octave: number } {
  const [letter, accidental] = (preferFlats ? FLAT_NAMES : SHARP_NAMES)[((midi % 12) + 12) % 12]!
  return { letter, accidental, octave: octaveOf(letter, accidental, midi) }
}

/**
 * The answer to submit for a note heard while `note` is on screen. A note with the same pitch
 * class takes the written spelling, so G♭ played as F♯ still lights up the G♭ button.
 */
export function playedAnswer(midi: number, note: Note, preferFlats: boolean): Answer {
  const samePitchClass = (midi - midiForNote(note)) % 12 === 0
  const { letter, accidental } = samePitchClass ? note : spellMidi(midi, preferFlats)
  return { letter, accidental, playedMidi: midi }
}
