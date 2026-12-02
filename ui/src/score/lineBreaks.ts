/** No line has more bars than this, however wide the screen: engravers aim for 3 to 5 a line. */
export const MAX_BARS_PER_LINE = 4

const PART = /<part\b[^>]*>[\s\S]*?<\/part>/
const MEASURE_START = /<measure\b[^>]*>/g
const PRINT_TAG = /<print\b([^>]*?)(\/?)>/
// Line and page breaks the composer may have written, which would override ours.
const NEW_SYSTEM_OR_PAGE = /\s+new-(?:system|page)="yes"/g

/**
 * Hides the part names (e.g. "Piano") that engravers print at the start of the first line, where
 * they take up width the music could use: the app is only ever for piano.
 */
export function withoutPartNames(musicxml: string): string {
  return musicxml.replace(/<part-name\b(?![^>]*print-object)([^>]*?)(\/?)>/g, '<part-name$1 print-object="no"$2>')
}

/** How many lines a piece of this many bars needs at most MAX_BARS_PER_LINE a line. */
export function linesFor(bars: number): number {
  return Math.max(1, Math.ceil(bars / MAX_BARS_PER_LINE))
}

/** Shares bars as evenly as possible between lines, longer lines first: 8 in 3 lines is 3 + 3 + 2. */
export function evenLines(bars: number, lines: number): number[] {
  const base = Math.floor(bars / lines)
  const extra = bars % lines
  return Array.from({ length: lines }, (_, i) => base + (i < extra ? 1 : 0))
}

/**
 * The fewest lines a piece fits on, with its bars shared evenly and at most MAX_BARS_PER_LINE a line.
 *
 * barWidths are the bars' widths at the engraver's natural spacing, and lineStart the room each line
 * needs before its first bar (clef and key signature). A line fits when its bars, spaced at least
 * squeeze of natural, plus lineStart fit in the available width. If even one bar a line doesn't
 * fit, every bar gets a line of its own (and is squeezed further).
 */
export function planLines(barWidths: number[], lineStart: number, available: number, squeeze: number): number[] {
  const bars = barWidths.length
  for (let lines = linesFor(bars); lines <= bars; lines++) {
    const sizes = evenLines(bars, lines)
    let first = 0
    const fits = sizes.every((size) => {
      const width = barWidths.slice(first, first + size).reduce((sum, w) => sum + w, 0)
      first += size
      return lineStart + width * squeeze <= available
    })
    if (fits) return sizes
  }
  return evenLines(bars, Math.max(bars, 1))
}

/** The number of bars in a MusicXML score's (single) part. */
export function barCount(musicxml: string): number {
  const part = PART.exec(musicxml)
  return part ? [...part[0].matchAll(MEASURE_START)].length : 0
}

/** Marks a bar as starting a new line, adding to a <print> already at its start rather than a second one. */
function markLineStart(body: string, bar: RegExpExecArray | RegExpMatchArray): string {
  const at = (bar.index ?? 0) + bar[0].length
  const rest = body.slice(at)
  const marked = /^\s*<print\b/.test(rest)
    ? rest.replace(PRINT_TAG, (_, attributes: string, close: string) => `<print${attributes} new-system="yes"${close}>`)
    : `<print new-system="yes"/>${rest}`
  return body.slice(0, at) + marked
}

/**
 * Lays a MusicXML score out on lines of the given numbers of bars (by default, as few lines as
 * MAX_BARS_PER_LINE allows, with the bars shared evenly: 8 as 4 + 4, 6 as 3 + 3).
 *
 * It marks where each line starts with MusicXML's standard system break, <print new-system="yes"/>,
 * for the engraver to follow, and drops any breaks already in the score. The first bar is marked
 * too: an engraver told to follow the score's breaks (Verovio's "encoded") falls back to its own
 * line breaks when there are none. The score has one part (the piano, on two staves); anything it
 * can't find is returned unchanged.
 */
export function withLineBreaks(musicxml: string, lineSizes?: number[]): string {
  const part = PART.exec(musicxml)
  if (!part) return musicxml

  let body = part[0].replace(NEW_SYSTEM_OR_PAGE, '')
  const starts = [...body.matchAll(MEASURE_START)]
  if (starts.length === 0) return musicxml
  const sizes = lineSizes ?? evenLines(starts.length, linesFor(starts.length))
  const lineStarts: RegExpExecArray[] = []
  let bar = 0
  for (const size of sizes) {
    const start = starts[bar]
    if (start === undefined) break
    lineStarts.push(start)
    bar += size
  }
  // Mark the later lines first, so the earlier matches' positions still hold.
  for (const start of lineStarts.reverse()) body = markLineStart(body, start)
  return musicxml.replace(part[0], () => body)
}
