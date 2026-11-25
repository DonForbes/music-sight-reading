import { describe, expect, it } from 'vitest'
import { answerText, type Note } from '../api'
import { frequencyToMidi, midiForNote, octaveOf, playedAnswer, spellMidi } from './midi'

const note = (letter: Note['letter'], accidental: Note['accidental'], octave: number): Note => ({
  letter,
  accidental,
  octave,
  clef: 'treble',
})

describe('frequencyToMidi', () => {
  it('rounds to the nearest semitone', () => {
    expect(frequencyToMidi(440)).toBe(69)
    expect(frequencyToMidi(261.63)).toBe(60)
    expect(frequencyToMidi(65.41)).toBe(36)
    // 40 cents flat or sharp still counts as A4.
    expect(frequencyToMidi(440 * 2 ** (-0.4 / 12))).toBe(69)
    expect(frequencyToMidi(440 * 2 ** (0.4 / 12))).toBe(69)
  })
})

describe('midiForNote', () => {
  it.each([
    ['C', 'natural', 4, 60],
    ['F', 'sharp', 3, 54],
    ['G', 'flat', 3, 54],
    ['E', 'sharp', 4, 65],
    ['B', 'sharp', 4, 72],
    ['C', 'flat', 4, 59],
  ] as const)('%s %s %i is %i', (letter, accidental, octave, midi) => {
    expect(midiForNote(note(letter, accidental, octave))).toBe(midi)
  })
})

describe('spelling', () => {
  it('spells with sharps or flats', () => {
    expect(spellMidi(61)).toEqual({ letter: 'C', accidental: 'sharp', octave: 4 })
    expect(spellMidi(61, true)).toEqual({ letter: 'D', accidental: 'flat', octave: 4 })
    expect(spellMidi(36)).toEqual({ letter: 'C', accidental: 'natural', octave: 2 })
  })

  it('keeps the written octave for C♭ and B♯', () => {
    expect(octaveOf('C', 'flat', 59)).toBe(4)
    expect(octaveOf('B', 'sharp', 72)).toBe(4)
  })

  it('uses the written spelling when the pitch class matches', () => {
    expect(playedAnswer(54, note('G', 'flat', 3), false)).toEqual({ letter: 'G', accidental: 'flat', playedMidi: 54 })
    // An octave out keeps the spelling, so the label shows which octave was played.
    expect(answerText(playedAnswer(66, note('G', 'flat', 3), false))).toBe('G♭4')
    expect(playedAnswer(55, note('G', 'flat', 3), true)).toEqual({ letter: 'G', accidental: 'natural', playedMidi: 55 })
  })
})
