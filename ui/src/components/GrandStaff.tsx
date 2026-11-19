import { useLayoutEffect } from 'react'
import { Accidental, Formatter, Renderer, Stave, StaveConnector, StaveNote } from 'vexflow/bravura'
import type { KeySignature, Note } from '../api'
import { useElementWidth } from '../useElementWidth'

// Logical drawing size; the SVG is scaled to fit the available width.
const LOGICAL_WIDTH = 280
const LOGICAL_HEIGHT = 250
const TREBLE_Y = 10
const BASS_Y = 110
const MAX_SCALE = 1.8
// Staves are drawn this much narrower (on screen, ~0.8 cm at 96 CSS px per inch) than the scaled
// logical width, so the note and clefs keep their size while the staff is shorter.
const WIDTH_TRIM_PX = 30

const VEXFLOW_ACCIDENTAL = { natural: '', sharp: '#', flat: 'b' } as const
const VEXFLOW_SIGN = { natural: 'n', sharp: '#', flat: 'b' } as const

/** VexFlow key spec, e.g. 'F#', 'Bbm'. */
function vexflowKey(key: KeySignature): string {
  return `${key.tonic}${VEXFLOW_ACCIDENTAL[key.tonicAccidental]}${key.mode === 'minor' ? 'm' : ''}`
}

interface Props {
  note: Note
  /** When set, the note's sharp or flat comes from the key signature unless the note shows its own sign. */
  keySignature?: KeySignature | null
  /** Called once the note has been drawn, so the answer timer starts when it is visible. */
  onDrawn?: () => void
}

/** Treble and bass staves joined by a brace, with a single crotchet on the clef given by the note. */
export function GrandStaff({ note, keySignature, onDrawn }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()

  useLayoutEffect(() => {
    const container = ref.current
    if (!container || width === 0) return

    const scale = Math.min(width / LOGICAL_WIDTH, MAX_SCALE)
    const drawnWidth = LOGICAL_WIDTH - WIDTH_TRIM_PX / scale
    container.replaceChildren()
    const renderer = new Renderer(container, Renderer.Backends.SVG)
    renderer.resize(drawnWidth * scale, LOGICAL_HEIGHT * scale)
    const context = renderer.getContext()
    context.scale(scale, scale)

    const staveWidth = drawnWidth - 30
    const treble = new Stave(20, TREBLE_Y, staveWidth).addClef('treble')
    const bass = new Stave(20, BASS_Y, staveWidth).addClef('bass')
    if (keySignature) {
      treble.addKeySignature(vexflowKey(keySignature))
      bass.addKeySignature(vexflowKey(keySignature))
    }
    treble.setContext(context).draw()
    bass.setContext(context).draw()
    new StaveConnector(treble, bass).setType('brace').setContext(context).draw()
    new StaveConnector(treble, bass).setType('singleLeft').setContext(context).draw()

    const accidental = VEXFLOW_ACCIDENTAL[note.accidental]
    const staveNote = new StaveNote({
      clef: note.clef,
      keys: [`${note.letter.toLowerCase()}${accidental}/${note.octave}`],
      duration: 'q',
      auto_stem: true,
    })
    // Tests from before accidentals existed drew a sharp or flat on the note whenever there was no key.
    const sign = note.shownAccidental ?? (keySignature || note.accidental === 'natural' ? null : note.accidental)
    if (sign) staveNote.addModifier(new Accidental(VEXFLOW_SIGN[sign]), 0)
    Formatter.FormatAndDraw(context, note.clef === 'treble' ? treble : bass, [staveNote])

    onDrawn?.()
  }, [ref, width, note, keySignature, onDrawn])

  return <div ref={ref} className="grand-staff" role="img" aria-label="Note on the grand staff" />
}
