import createVerovioModule from 'verovio/wasm'
import { VerovioToolkit } from 'verovio/esm'
import { beforeAll, describe, expect, it } from 'vitest'
import { engrave, SIDE_MARGIN_PX } from './engrave'

let engraver: VerovioToolkit

beforeAll(async () => {
  engraver = new VerovioToolkit(await createVerovioModule())
}, 30_000)

const note = (step: string, octave: number, duration: number, type: string, staff: number, voice: number) =>
  `<note><pitch><step>${step}</step><octave>${octave}</octave></pitch><duration>${duration}</duration>` +
  `<voice>${voice}</voice><type>${type}</type><staff>${staff}</staff></note>`

const ATTRIBUTES =
  '<attributes><divisions>4</divisions><key><fifths>-3</fifths><mode>major</mode></key>' +
  '<time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>' +
  '<clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>'

/** Bars of crotchets, or of semiquavers when dense, over crotchets in the left hand. */
function piece(bars: number, dense: boolean): string {
  const right = dense
    ? Array.from({ length: 16 }, (_, i) => note('CDEFGAB'.charAt(i % 7), 4, 1, '16th', 1, 1)).join('')
    : 'CDEF'.split('').map((s) => note(s, 4, 4, 'quarter', 1, 1)).join('')
  const left = 'CEGE'.split('').map((s) => note(s, 3, 4, 'quarter', 2, 5)).join('')
  const measures = Array.from(
    { length: bars },
    (_, i) => `<measure number="${i + 1}">${i === 0 ? ATTRIBUTES : ''}${right}<backup><duration>16</duration></backup>${left}</measure>`,
  )
  return (
    '<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><work><work-title>Test</work-title></work>' +
    `<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1">${measures.join('')}</part></score-partwise>`
  )
}

/** The number of bars on each line of an engraved score. */
function barsPerLine(svg: string): number[] {
  return svg
    .split(/<g[^>]*class="system"[^>]*>/)
    .slice(1)
    .map((line) => (line.match(/class="measure"/g) ?? []).length)
}

/** The page's size in Verovio's units (the outer viewBox). */
function pageSize(svg: string): { width: number; height: number } {
  const [, width, height] = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg) ?? []
  return { width: Number(width), height: Number(height) }
}

/** Verovio draws the music in a group shifted right by the left margin; this is that shift, in page units. */
function marginShift(svg: string): number {
  return Number(/class="page-margin" transform="translate\((-?[\d.]+)/.exec(svg)?.[1] ?? 0) / 10
}

/** Each line's staff-line start and end, in page units (the inner drawing is 10 times finer). */
function lineSpans(svg: string): { start: number; end: number }[] {
  const shift = marginShift(svg)
  return svg
    .split(/<g[^>]*class="system"[^>]*>/)
    .slice(1)
    .map((line) => {
      const staffLines = [...line.matchAll(/<path d="M(\d+) (\d+) L(\d+) \2"/g)]
      return {
        start: shift + Math.min(...staffLines.map((m) => Number(m[1]))) / 10,
        end: shift + Math.max(...staffLines.map((m) => Number(m[3]))) / 10,
      }
    })
}

/** The leftmost x of anything drawn, in page units: below zero would be cut off. */
function leftmost(svg: string): number {
  const music = svg.slice(svg.indexOf('class="page-margin"'))
  const xs = [...music.matchAll(/(?:<path d="M|\bx=")(-?[\d.]+)/g)].map((m) => Number(m[1]) / 10)
  return marginShift(svg) + Math.min(...xs)
}

/** Where the staff lines end, against the inner drawing's width: nothing may run off the page. */
function fitsThePage(svg: string): boolean {
  const width = Number(/<svg class="definition-scale"[^>]*viewBox="0 0 ([\d.]+) /.exec(svg)?.[1])
  const ends = [...svg.matchAll(/<path d="M(\d+) (\d+) L(\d+) \2"/g)].map((m) => Number(m[3]))
  return ends.length > 0 && Math.max(...ends) <= width
}

describe('engrave', () => {
  it.each([
    [4, false, [4]],
    [4, true, [4]],
    [6, false, [3, 3]],
    [8, false, [4, 4]],
    [8, true, [4, 4]],
  ])('%i bars (dense: %s) go on lines of %j', (bars, dense, expected) => {
    const svg = engrave(engraver, piece(bars, dense))
    expect(barsPerLine(svg)).toEqual(expected)
    expect(fitsThePage(svg)).toBe(true)
  })

  it('stretches every line to the full width, the last one too', () => {
    for (const bars of [4, 7]) {
      const svg = engrave(engraver, piece(bars, false))
      const { width } = pageSize(svg)
      for (const { start, end } of lineSpans(svg)) {
        expect(start).toBeLessThan(width * 0.1) // the line starts near the left
        expect(end).toBeGreaterThan(width * 0.95) // and runs to the right margin
      }
    }
  })

  it('keeps the side margins to SIDE_MARGIN_PX at the size it is shown at', () => {
    const box = { width: 390, height: 700 } // a phone held upright
    const svg = engrave(engraver, piece(8, false), box)
    const { width } = pageSize(svg)
    const toPixels = box.width / width
    for (const { start, end } of lineSpans(svg)) {
      // The lines start and end SIDE_MARGIN_PX from the sides: no room is kept for a part name.
      expect(start * toPixels).toBeCloseTo(SIDE_MARGIN_PX, 0)
      expect((width - end) * toPixels).toBeCloseTo(SIDE_MARGIN_PX, 0)
    }
    expect(leftmost(svg)).toBeGreaterThanOrEqual(0) // the brace isn't cut off
  })

  it('keeps the brace inside the page on a wide screen', () => {
    const svg = engrave(engraver, piece(4, false), { width: 1600, height: 900 })
    expect(leftmost(svg)).toBeGreaterThanOrEqual(0)
  })

  it('widens the page to fill a landscape screen instead of leaving gaps at the sides', () => {
    for (const bars of [4, 8]) {
      const box = { width: 844, height: 300 } // a phone held sideways, below the title bar
      const svg = engrave(engraver, piece(bars, false), box)
      const { width, height } = pageSize(svg)
      // At least as wide, for its height, as the screen: fitted to the width, so the lines span it.
      expect(width / height).toBeGreaterThanOrEqual((box.width / box.height) * 0.98)
      expect(barsPerLine(svg)).toEqual(bars > 4 ? [4, 4] : [4])
      expect(fitsThePage(svg)).toBe(true)
    }
  })

  it('leaves the title off the score', () => {
    // The title bar shows it; the score's work-title is "Test".
    expect(engrave(engraver, piece(4, false))).not.toMatch(/>\s*Test\s*</)
  })

  it('draws dense music on a wider page rather than squashing it', () => {
    const width = (svg: string) => Number(/viewBox="0 0 ([\d.]+) /.exec(svg)?.[1])
    expect(width(engrave(engraver, piece(8, false)))).toBe(2100)
    expect(width(engrave(engraver, piece(8, true)))).toBeGreaterThan(2100)
  })
})
