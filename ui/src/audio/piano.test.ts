import { describe, expect, it } from 'vitest'
import { nearestSample, SAMPLE_NOTES, sampleUrl } from './piano'
import { base64ToBytes } from './scoreNotes'

describe('sampleUrl', () => {
  it('names the sample files as they are served', () => {
    expect(SAMPLE_NOTES.map(sampleUrl)).toEqual(
      ['C2', 'Fs2', 'C3', 'Fs3', 'C4', 'Fs4', 'C5', 'Fs5', 'C6', 'Fs6', 'C7'].map((name) => `/piano/${name}.mp3`),
    )
  })
})

describe('nearestSample', () => {
  it('plays a sampled note as it is', () => {
    expect(nearestSample(60)).toBe(60)
  })

  it('shifts any note in range by at most three semitones', () => {
    for (let midi = 36; midi <= 96; midi++) expect(Math.abs(nearestSample(midi) - midi)).toBeLessThanOrEqual(3)
  })

  it('takes the lower sample when two are as near', () => {
    expect(nearestSample(63)).toBe(60)
  })

  it('stretches the outermost samples beyond the range', () => {
    expect(nearestSample(28)).toBe(36)
    expect(nearestSample(100)).toBe(96)
  })
})

describe('base64ToBytes', () => {
  it('decodes the MIDI header Verovio starts with', () => {
    expect(Array.from(base64ToBytes('TVRoZA=='))).toEqual([0x4d, 0x54, 0x68, 0x64])
  })
})
