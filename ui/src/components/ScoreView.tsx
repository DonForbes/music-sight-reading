import { useEffect, useState } from 'react'
import type { VerovioToolkit } from 'verovio/esm'
import { useElementWidth } from '../useElementWidth'

// Verovio (LGPL-3.0, https://www.verovio.org) engraves the MusicXML. Its WebAssembly build is
// several megabytes, so it is loaded the first time a score is shown, and only once.
let toolkit: Promise<VerovioToolkit> | null = null

function loadToolkit(): Promise<VerovioToolkit> {
  toolkit ??= Promise.all([import('verovio/wasm'), import('verovio/esm')]).then(
    async ([wasm, esm]) => new esm.VerovioToolkit(await wasm.default()),
  )
  return toolkit
}

/** Verovio's scale in percent: smaller on a phone so a few bars fit on each line. */
function scaleFor(width: number): number {
  return width < 500 ? 30 : 40
}

function render(engraver: VerovioToolkit, musicxml: string, width: number): string {
  const scale = scaleFor(width)
  engraver.setOptions({
    scale,
    // Verovio's page units are scaled, so this makes the page exactly as wide as the element.
    pageWidth: Math.round((width * 100) / scale),
    // One tall page that grows to fit, so the whole piece scrolls as a single score.
    pageHeight: 60000,
    adjustPageHeight: true,
    breaks: 'auto',
    pageMarginLeft: 30,
    pageMarginRight: 30,
    pageMarginTop: 30,
    pageMarginBottom: 30,
    header: 'auto',
    footer: 'none',
    svgViewBox: true,
  })
  if (!engraver.loadData(musicxml)) throw new Error('The music could not be read.')
  const pages: string[] = []
  for (let page = 1; page <= engraver.getPageCount(); page++) pages.push(engraver.renderToSVG(page))
  return pages.join('')
}

interface Props {
  musicxml: string
}

/** Draws a MusicXML score across the full width of its container, re-laid out when that changes. */
export function ScoreView({ musicxml }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const [svg, setSvg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (width === 0) return
    let cancelled = false
    loadToolkit()
      .then((engraver) => !cancelled && setSvg(render(engraver, musicxml, width)))
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : 'The music could not be drawn.'))
    return () => {
      cancelled = true
    }
  }, [musicxml, width])

  return (
    <div ref={ref} className="score paper">
      {error ? (
        <p className="error">{error}</p>
      ) : svg ? (
        // Verovio's own SVG output, engraved from the score; it escapes the score's text.
        <div className="score-svg" dangerouslySetInnerHTML={{ __html: svg }} />
      ) : (
        <p className="muted center">Drawing the music…</p>
      )}
    </div>
  )
}
