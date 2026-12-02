import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { VerovioToolkit } from 'verovio/esm'
import { type Box, engrave } from '../score/engrave'

// Verovio (LGPL-3.0, https://www.verovio.org) engraves the MusicXML. Its WebAssembly build is
// several megabytes, so it is loaded the first time a score is shown, and only once.
let toolkit: Promise<VerovioToolkit> | null = null

function loadToolkit(): Promise<VerovioToolkit> {
  toolkit ??= Promise.all([import('verovio/wasm'), import('verovio/esm')]).then(
    async ([wasm, esm]) => new esm.VerovioToolkit(await wasm.default()),
  )
  return toolkit
}

/** The size of an element's content box, in whole pixels; it changes only when the size really does. */
function useContentBox<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [box, setBox] = useState<Box | null>(null)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return
      const width = Math.round(entry.contentRect.width)
      const height = Math.round(entry.contentRect.height)
      setBox((last) => (last && last.width === width && last.height === height ? last : { width, height }))
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, box] as const
}

interface Props {
  musicxml: string
}

/**
 * Draws a MusicXML score filling the width of its container: on one line, or on two when it is
 * longer than four bars, each line reaching across the full width with narrow side margins. It is
 * laid out again for the container's size, so it fills the screen whichever way the phone is held.
 */
export function ScoreView({ musicxml }: Props) {
  const [ref, box] = useContentBox<HTMLDivElement>()
  const [svg, setSvg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (box === null || box.width === 0) return
    let cancelled = false
    loadToolkit()
      .then((engraver) => !cancelled && setSvg(engrave(engraver, musicxml, box)))
      .catch((e: unknown) => !cancelled && setError(e instanceof Error ? e.message : 'The music could not be drawn.'))
    return () => {
      cancelled = true
    }
  }, [musicxml, box])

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
