import { describe, expect, it } from 'vitest'
import { keysFor, type KeySignatureChoice } from './api'

const choices: KeySignatureChoice[] = [
  {
    fifths: 0,
    keys: [
      { tonic: 'C', tonicAccidental: 'natural', mode: 'major', fifths: 0 },
      { tonic: 'A', tonicAccidental: 'natural', mode: 'minor', fifths: 0 },
    ],
  },
  { fifths: -2, keys: [{ tonic: 'B', tonicAccidental: 'flat', mode: 'major', fifths: -2 }] },
]

describe('keysFor', () => {
  it('names the major and its relative minor, with no sharps or flats counted', () => {
    expect(keysFor(choices, 0)).toBe('C major · A minor')
    expect(keysFor(choices, -2)).toBe('B♭ major')
  })

  it('is empty for a signature that is not one of the choices', () => {
    expect(keysFor(choices, 3)).toBe('')
  })
})
