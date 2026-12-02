import type { VerovioToolkit } from 'verovio/esm'
import { planLines, withLineBreaks, withoutPartNames } from './lineBreaks'

// Sizes on screen. CSS pixels are a fixed physical size by definition (96 to the inch), which
// phones and tablets keep roughly to, so a staff height in millimetres reads about the same anywhere.
const PX_PER_MM = 96 / 25.4
// Verovio draws a staff (four spaces, five lines) 72 of its units tall, at scale 100.
const STAFF_UNITS = 72
// Engraving practice: about 7 mm is the standard staff for performers, 6.5 to 8 mm covers most
// music, and larger suits a screen read from further away. Below 6 mm the score scrolls instead.
const TARGET_STAFF_MM = 7
const LARGER_STAFF_MM = [9, 8] as const
const SMALLER_STAFF_MM = [6.5, 6] as const
// Bars may be spaced down to this share of Verovio's natural spacing to fit more on a line.
const MAX_SQUEEZE = 0.8
// The least space left and right of the lines, in CSS pixels as shown.
export const SIDE_MARGIN_PX = 16
// The least side margin, in Verovio's units: the brace joining the two staves is drawn up to about
// 43 units left of the line, inside the margin, and must not be cut off. At 7 to 9 mm staves this
// is the larger, 18 to 24 px: with the score's own spacing each side stays well inside 1 cm.
const MIN_SIDE_MARGIN = 50

const LAYOUT = {
  scale: 100,
  // One tall page that grows to fit, so the whole piece is a single score.
  pageHeight: 60000,
  adjustPageHeight: true,
  pageMarginTop: 50,
  pageMarginBottom: 50,
  // Every line is stretched to the full width, the last one too: by default Verovio leaves a last
  // line shorter than 80% of the page at its natural length.
  minLastJustification: 0,
  // No title or composer over the music: the player's title bar already shows the title.
  header: 'none',
  footer: 'none',
  // The SVG gets a viewBox and no fixed size: it is shown at the width it was laid out for.
  svgViewBox: true,
} as const

/** The space the score is shown in, in CSS pixels. */
export interface Box {
  width: number
  height: number
}

/** An engraved score, and how it was laid out. */
export interface Engraved {
  svg: string
  /** The staff height on screen, in millimetres. */
  staffMm: number
  /** The number of bars on each line. */
  lines: number[]
  /** The score's height on screen, in CSS pixels; more than the box's means it scrolls. */
  heightPx: number
}

interface Candidate {
  staffMm: number
  lines: number[]
  /** Renders it, once. */
  engraved: () => Engraved
}

/** The size of an SVG Verovio drew with svgViewBox, in its units. */
function drawnSize(svg: string): { width: number; height: number } {
  const match = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg)
  return { width: Number(match?.[1] ?? 0), height: Number(match?.[2] ?? 0) }
}

/**
 * Each bar's width at Verovio's natural spacing, from a rendering on one line with no margins, and
 * the room a line needs before its first bar (clef, key and time signature, as on the first line).
 */
function measureBars(svg: string): { widths: number[]; lineStart: number } {
  const ends = svg
    .split(/<g[^>]*class="measure"[^>]*>/)
    .slice(1)
    .map((bar) => Number(/class="barLine"[^>]*>\s*<path d="M(\d+)/.exec(bar)?.[1] ?? Number.NaN) / 10)
    .filter((end) => Number.isFinite(end))
  const widths = ends.map((end, i) => end - (i === 0 ? 0 : ends[i - 1]!))
  const later = widths.slice(1).sort((a, b) => a - b)
  const typical = later.length > 0 ? later[Math.floor(later.length / 2)]! : 0
  const lineStart = Math.max(0, (widths[0] ?? 0) - typical)
  return { widths: widths.map((width, i) => (i === 0 ? width - lineStart : width)), lineStart }
}

/**
 * Engraves a MusicXML score as SVG for the box it will be shown in, as readably as the box allows.
 *
 * The staff is sized in millimetres on screen, about 7 mm, and the page is exactly as wide as the
 * box holds at that size, so the music is drawn at that size rather than scaled to fit. Each bar's
 * natural width is measured and the piece goes on as few lines as its bars fit (at most four bars a
 * line, shared evenly, spaced no tighter than 80% of natural), every line stretched to the full
 * width. On a larger screen the staff grows, up to 9 mm, while the piece needs no more lines and
 * still fits the box's height; on a small one it shrinks to 6.5 or 6 mm if that makes it fit.
 * Otherwise the score is taller than the box and scrolls: smaller than 6 mm is hard to read.
 *
 * The part name and title aren't drawn, so each line starts at the margin.
 */
export function engraveForScreen(engraver: VerovioToolkit, musicxml: string, box: Box): Engraved {
  const xml = withoutPartNames(musicxml)

  engraver.setOptions({ ...LAYOUT, pageWidth: 2100, pageMarginLeft: 0, pageMarginRight: 0, breaks: 'none' })
  if (!engraver.loadData(xml)) throw new Error('The music could not be read.')
  const { widths, lineStart } = measureBars(engraver.renderToSVG(1))

  const candidate = (staffMm: number): Candidate => {
    const pxPerUnit = (staffMm * PX_PER_MM) / STAFF_UNITS
    const pageWidth = Math.round(box.width / pxPerUnit)
    const margin = Math.max(MIN_SIDE_MARGIN, Math.round(SIDE_MARGIN_PX / pxPerUnit))
    const lines = planLines(widths, lineStart, pageWidth - 2 * margin, MAX_SQUEEZE)
    let rendered: Engraved | undefined
    return {
      staffMm,
      lines,
      engraved: () => {
        if (!rendered) {
          engraver.setOptions({ ...LAYOUT, pageWidth, pageMarginLeft: margin, pageMarginRight: margin, breaks: 'encoded' })
          engraver.loadData(withLineBreaks(xml, lines))
          const pages: string[] = []
          for (let page = 1; page <= engraver.getPageCount(); page++) pages.push(engraver.renderToSVG(page))
          const svg = pages.join('')
          rendered = { svg, staffMm, lines, heightPx: drawnSize(svg).height * pxPerUnit }
        }
        return rendered
      },
    }
  }
  const fits = (c: Candidate) => c.engraved().heightPx <= box.height

  const target = candidate(TARGET_STAFF_MM)
  if (fits(target)) {
    // Room to spare: a larger staff, as long as it needs no more lines and still fits.
    const larger = LARGER_STAFF_MM.map(candidate).find((c) => c.lines.length <= target.lines.length && fits(c))
    return (larger ?? target).engraved()
  }
  // Too tall: a smaller staff if that makes it fit, else the one with the fewest lines to scroll.
  const smaller = SMALLER_STAFF_MM.map(candidate)
  const fitting = smaller.find(fits)
  if (fitting) return fitting.engraved()
  const fewest = [target, ...smaller].reduce((best, c) => (c.lines.length < best.lines.length ? c : best))
  return fewest.engraved()
}

/** The SVG of engraveForScreen. */
export function engrave(engraver: VerovioToolkit, musicxml: string, box: Box): string {
  return engraveForScreen(engraver, musicxml, box).svg
}
