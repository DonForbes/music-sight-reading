import { describe, expect, it } from 'vitest'
import { barCount, linesFor, withLineBreaks, withoutPartNames } from './lineBreaks'

const bar = (n: number, extra = '') => `<measure number="${n}">${extra}<note><rest/><duration>4</duration></note></measure>`

function score(bars: number, barExtras: Record<number, string> = {}): string {
  const measures = Array.from({ length: bars }, (_, i) => bar(i + 1, barExtras[i + 1]))
  return `<?xml version="1.0"?><score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">${measures.join('')}</part></score-partwise>`
}

/** The bar numbers that start a new line. */
function lineStarts(musicxml: string): number[] {
  return [...musicxml.matchAll(/<measure number="(\d+)"[^>]*>\s*<print\b[^>]*new-system="yes"/g)].map((m) => Number(m[1]))
}

describe('withLineBreaks', () => {
  it('keeps four bars or fewer on one line', () => {
    expect(lineStarts(withLineBreaks(score(4)))).toEqual([1])
    expect(lineStarts(withLineBreaks(score(1)))).toEqual([1])
    expect(linesFor(4)).toBe(1)
  })

  it('splits longer pieces evenly over two lines', () => {
    expect(lineStarts(withLineBreaks(score(8)))).toEqual([1, 5])
    expect(lineStarts(withLineBreaks(score(6)))).toEqual([1, 4])
    expect(lineStarts(withLineBreaks(score(5)))).toEqual([1, 4])
    expect(lineStarts(withLineBreaks(score(7)))).toEqual([1, 5])
    expect(linesFor(5)).toBe(2)
  })

  it('counts the bars', () => {
    expect(barCount(score(6))).toBe(6)
    expect(barCount('<score-partwise/>')).toBe(0)
  })

  it('drops line and page breaks the composer wrote', () => {
    const marked = score(8, { 3: '<print new-system="yes"/>', 7: '<print new-page="yes"/>' })
    const result = withLineBreaks(marked)
    expect(lineStarts(result)).toEqual([1, 5])
    expect(result).not.toContain('new-page')
    // A four-bar piece loses its breaks too, so it stays on one line.
    expect(lineStarts(withLineBreaks(score(4, { 3: '<print new-system="yes"/>' })))).toEqual([1])
  })

  it('adds the break to a <print> already at the start of the bar', () => {
    const result = withLineBreaks(score(8, { 5: '<print><system-layout/></print>' }))
    expect(result).toContain('<measure number="5"><print new-system="yes"><system-layout/></print>')
    expect(result.match(/<print\b/g)).toHaveLength(2) // bar 1's new one, and bar 5's own
  })

  it('hides part names', () => {
    expect(withoutPartNames('<score-part id="P1"><part-name>Piano</part-name></score-part>')).toBe(
      '<score-part id="P1"><part-name print-object="no">Piano</part-name></score-part>',
    )
    expect(withoutPartNames('<part-name/>')).toBe('<part-name print-object="no"/>')
    const hidden = '<part-name print-object="no">Piano</part-name>'
    expect(withoutPartNames(hidden)).toBe(hidden)
  })

  it('leaves anything without a part alone', () => {
    expect(withLineBreaks('<score-partwise/>')).toBe('<score-partwise/>')
  })
})
