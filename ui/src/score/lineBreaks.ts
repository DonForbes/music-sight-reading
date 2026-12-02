/** Pieces longer than this are shown on two lines; shorter ones fit on one. */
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

/** How many lines a piece of this many bars is shown on: one, or two when it is longer than four bars. */
export function linesFor(bars: number): number {
  return bars > MAX_BARS_PER_LINE ? 2 : 1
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
 * Lays a MusicXML score out on one line, or, when it has more than MAX_BARS_PER_LINE bars, on two
 * lines with the bars shared evenly (8 bars as 4 + 4, 6 as 3 + 3).
 *
 * It marks where each line starts with MusicXML's standard system break, <print new-system="yes"/>,
 * for the engraver to follow, and drops any breaks already in the score. The first bar is marked
 * too: an engraver told to follow the score's breaks (Verovio's "encoded") falls back to its own
 * line breaks when there are none. The score has one part (the piano, on two staves); anything it
 * can't find is returned unchanged.
 */
export function withLineBreaks(musicxml: string): string {
  const part = PART.exec(musicxml)
  if (!part) return musicxml

  let body = part[0].replace(NEW_SYSTEM_OR_PAGE, '')
  const starts = [...body.matchAll(MEASURE_START)]
  const first = starts[0]
  if (first === undefined) return musicxml
  const second = linesFor(starts.length) === 2 ? starts[Math.ceil(starts.length / 2)] : undefined
  // Mark the later line first, so the earlier match's position still holds.
  if (second !== undefined) body = markLineStart(body, second)
  body = markLineStart(body, first)
  return musicxml.replace(part[0], () => body)
}
