import { describe, expect, it } from 'vitest'
import { signatureLabel, signatureSymbol } from './api'

describe('key signature labels', () => {
  it('names no signature, sharps and flats', () => {
    expect(signatureLabel(0)).toBe('No sharps or flats')
    expect(signatureLabel(1)).toBe('1 sharp')
    expect(signatureLabel(-3)).toBe('3 flats')
  })

  it('shows them as symbols on the buttons', () => {
    expect([0, 2, -5].map(signatureSymbol)).toEqual(['♮', '2♯', '5♭'])
  })
})
