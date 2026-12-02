import createVerovioModule from 'verovio/wasm'
import { VerovioToolkit } from 'verovio/esm'
import { beforeAll, describe, expect, it } from 'vitest'
import { type Box, engraveForScreen, SIDE_MARGIN_PX } from './engrave'
import { MAX_BARS_PER_LINE } from './lineBreaks'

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

const PHONE_UPRIGHT: Box = { width: 370, height: 640 }
const PHONE_SIDEWAYS: Box = { width: 820, height: 300 }
const DESKTOP: Box = { width: 1200, height: 760 }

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

/** The number of bars on each drawn line. */
function barsPerLine(svg: string): number[] {
  return svg
    .split(/<g[^>]*class="system"[^>]*>/)
    .slice(1)
    .map((line) => (line.match(/class="measure"/g) ?? []).length)
}

/** The leftmost x of anything drawn, in page units: below zero would be cut off. */
function leftmost(svg: string): number {
  const music = svg.slice(svg.indexOf('class="page-margin"'))
  const xs = [...music.matchAll(/(?:<path d="M|\bx=")(-?[\d.]+)/g)].map((m) => Number(m[1]) / 10)
  return marginShift(svg) + Math.min(...xs)
}

/** The drawn staff height in millimetres when the page is shown at the box's width. */
function staffMmOnScreen(svg: string, box: Box): number {
  const staff = /<g[^>]*class="staff"[^>]*>([\s\S]*?)<\/g>/.exec(svg)?.[1] ?? ''
  const ys = [...staff.matchAll(/<path d="M\d+ (\d+) L\d+ \1"/g)].map((m) => Number(m[1]) / 10)
  const pxPerUnit = box.width / pageSize(svg).width
  return ((Math.max(...ys) - Math.min(...ys)) * pxPerUnit * 25.4) / 96
}

describe('engraveForScreen', () => {
  it.each([
    ['a phone held upright', PHONE_UPRIGHT],
    ['a phone held sideways', PHONE_SIDEWAYS],
    ['a desktop window', DESKTOP],
  ])('keeps the staff a readable size on %s', (_, box) => {
    for (const dense of [false, true]) {
      const engraved = engraveForScreen(engraver, piece(8, dense), box)
      const drawn = staffMmOnScreen(engraved.svg, box)
      expect(drawn).toBeCloseTo(engraved.staffMm, 1)
      expect(engraved.staffMm).toBeGreaterThanOrEqual(6)
      expect(engraved.staffMm).toBeLessThanOrEqual(9)
    }
  })

  it('puts plain bars four to a line on a large screen, at a larger staff', () => {
    const engraved = engraveForScreen(engraver, piece(8, false), DESKTOP)
    expect(barsPerLine(engraved.svg)).toEqual([4, 4])
    expect(engraved.staffMm).toBeGreaterThan(7)
  })

  it('takes fewer bars a line on a phone held upright, and fewer still when they are busy', () => {
    const plain = engraveForScreen(engraver, piece(8, false), PHONE_UPRIGHT)
    const dense = engraveForScreen(engraver, piece(8, true), PHONE_UPRIGHT)
    expect(Math.max(...plain.lines)).toBeLessThan(MAX_BARS_PER_LINE)
    expect(Math.max(...dense.lines)).toBeLessThanOrEqual(Math.max(...plain.lines))
    expect(barsPerLine(plain.svg)).toEqual(plain.lines)
    // Shared evenly: no line has more than one bar more than another.
    expect(Math.max(...plain.lines) - Math.min(...plain.lines)).toBeLessThanOrEqual(1)
  })

  it('fits the height when it can, and otherwise scrolls rather than going below 6 mm', () => {
    const sideways = engraveForScreen(engraver, piece(8, false), PHONE_SIDEWAYS)
    if (sideways.heightPx > PHONE_SIDEWAYS.height) expect(sideways.staffMm).toBeGreaterThanOrEqual(6)
    const fourBars = engraveForScreen(engraver, piece(4, false), PHONE_SIDEWAYS)
    expect(fourBars.heightPx).toBeLessThanOrEqual(PHONE_SIDEWAYS.height)
  })

  it('stretches every line to the full width, with side margins under 1 cm', () => {
    for (const box of [PHONE_UPRIGHT, PHONE_SIDEWAYS, DESKTOP]) {
      const { svg } = engraveForScreen(engraver, piece(7, false), box)
      const { width } = pageSize(svg)
      const toPixels = box.width / width
      const oneCm = 96 / 2.54
      for (const { start, end } of lineSpans(svg)) {
        // At least SIDE_MARGIN_PX, more only where the brace needs it; the two sides match.
        const left = start * toPixels
        const right = (width - end) * toPixels
        expect(left).toBeGreaterThanOrEqual(SIDE_MARGIN_PX - 0.5)
        expect(left + 5).toBeLessThan(oneCm) // with the score's 4px spacing and 1px border
        expect(right).toBeCloseTo(left, 0)
      }
      expect(leftmost(svg)).toBeGreaterThanOrEqual(0) // the brace isn't cut off
    }
  })

  it('leaves the title and the part name off the score', () => {
    const { svg } = engraveForScreen(engraver, piece(4, false), DESKTOP)
    expect(svg).not.toMatch(/>\s*Test\s*</)
    expect(svg).not.toMatch(/>\s*Piano\s*</)
  })
})
