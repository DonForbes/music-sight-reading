import type { VerovioToolkit } from 'verovio/esm'

// Verovio (LGPL-3.0, https://www.verovio.org) engraves the MusicXML and turns it into MIDI to play.
// Its WebAssembly build is several megabytes, so it is loaded the first time it is needed, and only once.
let toolkit: Promise<VerovioToolkit> | null = null

export function loadToolkit(): Promise<VerovioToolkit> {
  toolkit ??= Promise.all([import('verovio/wasm'), import('verovio/esm')]).then(
    async ([wasm, esm]) => new esm.VerovioToolkit(await wasm.default()),
  )
  return toolkit
}
