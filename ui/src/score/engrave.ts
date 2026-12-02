import type { VerovioToolkit } from 'verovio/esm'
import { barCount, linesFor, withLineBreaks, withoutPartNames } from './lineBreaks'

// Verovio's own page units, at scale 100: a printed (A4) page is 2100 wide.
const MIN_PAGE_WIDTH = 2100
// Lines may be up to this much tighter than Verovio's natural spacing before the page widens.
const MAX_SQUEEZE = 0.8
// The space left and right of the lines, in CSS pixels as shown: about half a centimetre, which
// with the score's own small border keeps each side well inside 1 cm.
export const SIDE_MARGIN_PX = 16
// The least side margin, in Verovio's units: the brace joining the two staves is drawn up to about
// 43 units left of the line, inside the margin, and must not be cut off. Also used when the size the
// score will be shown at isn't known.
const MIN_SIDE_MARGIN = 50

const LAYOUT = {
  scale: 100,
  // One tall page that grows to fit, so the whole piece is a single score.
  pageHeight: 60000,
  adjustPageHeight: true,
  pageMarginTop: 50,
  pageMarginBottom: 50,
  // Every line is stretched to the full width, the last one too: by default Verovio leaves a last
  // line shorter than 80% of the page (a one-line piece, or the 3 in 4 + 3) at its natural length.
  minLastJustification: 0,
  // No title or composer over the music: the player's title bar already shows the title.
  header: 'none',
  footer: 'none',
  // The SVG gets a viewBox and no fixed size, so it scales to whatever size it is shown at.
  svgViewBox: true,
} as const

/** The space the score is shown in, in CSS pixels. */
export interface Box {
  width: number
  height: number
}

/** The size of an SVG Verovio drew with svgViewBox, in page units at scale 100. */
function drawnSize(svg: string): { width: number; height: number } {
  const match = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg)
  return { width: Number(match?.[1] ?? 0), height: Number(match?.[2] ?? 0) }
}

/**
 * Engraves a MusicXML score as SVG: on one line, or on two lines of equal bars when it is longer
 * than four bars (see withLineBreaks). Every line is stretched to the full width, and the part name
 * isn't printed, so each line starts right at the margin.
 *
 * It is first drawn on a single line to measure its natural width. The page is then that width
 * shared between the lines, allowing them to be a little tighter, but never narrower than a
 * printed page, so a dense piece is drawn smaller rather than squashed. When the box it will be
 * shown in is given, the side margins are set to SIDE_MARGIN_PX at that size (but never so narrow
 * that the brace is cut off), and a page that would be fitted to the box's height (leaving gaps at
 * the sides, as in landscape) is widened to the box's proportions, so the lines reach across it.
 */
export function engrave(engraver: VerovioToolkit, musicxml: string, box?: Box): string {
  const xml = withLineBreaks(withoutPartNames(musicxml))
  const lines = linesFor(barCount(musicxml))

  engraver.setOptions({ ...LAYOUT, pageWidth: MIN_PAGE_WIDTH, breaks: 'none' })
  if (!engraver.loadData(xml)) throw new Error('The music could not be read.')
  const natural = drawnSize(engraver.renderToSVG(1)).width

  const layOut = (pageWidth: number): string => {
    const margin =
      box && box.width > 0 ? Math.max(MIN_SIDE_MARGIN, Math.round((SIDE_MARGIN_PX * pageWidth) / box.width)) : MIN_SIDE_MARGIN
    engraver.setOptions({ ...LAYOUT, pageWidth, pageMarginLeft: margin, pageMarginRight: margin, breaks: 'encoded' })
    engraver.loadData(xml)
    const pages: string[] = []
    for (let page = 1; page <= engraver.getPageCount(); page++) pages.push(engraver.renderToSVG(page))
    return pages.join('')
  }

  let pageWidth = Math.max(MIN_PAGE_WIDTH, Math.round((natural / lines) * MAX_SQUEEZE))
  let svg = layOut(pageWidth)
  if (box && box.width > 0 && box.height > 0) {
    // Widening barely changes the height, so twice is enough to settle on the box's proportions.
    for (let pass = 0; pass < 2; pass++) {
      const drawn = drawnSize(svg)
      const fitted = Math.round(drawn.height * (box.width / box.height))
      if (fitted <= pageWidth * 1.01) break // Fitted to the width already: the lines span it.
      pageWidth = fitted
      svg = layOut(pageWidth)
    }
  }
  return svg
}
