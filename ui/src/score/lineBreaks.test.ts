import { describe, expect, it } from 'vitest'
import { barCount, evenLines, linesFor, planLines, withLineBreaks, withoutPartNames } from './lineBreaks'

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

  it('breaks at any given line lengths', () => {
    expect(lineStarts(withLineBreaks(score(8), [3, 3, 2]))).toEqual([1, 4, 7])
    expect(lineStarts(withLineBreaks(score(8), [2, 2, 2, 2]))).toEqual([1, 3, 5, 7])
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

describe('evenLines', () => {
  it('shares bars evenly, longer lines first', () => {
    expect(evenLines(8, 2)).toEqual([4, 4])
    expect(evenLines(8, 3)).toEqual([3, 3, 2])
    expect(evenLines(7, 2)).toEqual([4, 3])
    expect(evenLines(4, 1)).toEqual([4])
  })
})

describe('planLines', () => {
  const crotchets = Array<number>(8).fill(300) // natural widths of plain bars
  const lineStart = 185 // clef, key and time signature

  it('uses as few lines as fit, never more than four bars a line', () => {
    expect(planLines(crotchets, lineStart, 5000, 0.8)).toEqual([4, 4])
    expect(planLines(crotchets.slice(0, 4), lineStart, 5000, 0.8)).toEqual([4])
  })

  it('takes more, shorter lines on a narrow screen', () => {
    // 3 bars squeezed to 80% need 185 + 720 = 905; 4 would need 1145.
    expect(planLines(crotchets, lineStart, 1000, 0.8)).toEqual([3, 3, 2])
    expect(planLines(crotchets, lineStart, 700, 0.8)).toEqual([2, 2, 2, 2])
  })

  it('weighs each line by its own bars, so busy bars get more room', () => {
    // Six plain bars go 3 + 3 (185 + 720 each); with three busy bars together, the first line
    // would need 185 + 1920, so they go 2 + 2 + 2 (at most 185 + 1280).
    expect(planLines(Array<number>(6).fill(300), lineStart, 1500, 0.8)).toEqual([3, 3])
    expect(planLines([800, 800, 800, 300, 300, 300], lineStart, 1500, 0.8)).toEqual([2, 2, 2])
  })

  it('gives every bar its own line when even one is too wide', () => {
    expect(planLines([900, 900, 900], lineStart, 500, 0.8)).toEqual([1, 1, 1])
  })
})
