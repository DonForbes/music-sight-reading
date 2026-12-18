import { useLayoutEffect } from 'react'
import { Accidental, Formatter, Renderer, Stave, StaveConnector, StaveNote } from 'vexflow/bravura'
import type { Clef, KeySignature, Note } from '../api'
import { useElementWidth } from '../useElementWidth'

// Logical drawing size; the SVG is scaled to fit the available width.
const LOGICAL_WIDTH = 280
const LOGICAL_HEIGHT = 250
// A single alto or tenor stave needs only the room of one stave plus its ledger lines.
const SINGLE_STAVE_LOGICAL_HEIGHT = 140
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
  /** The note to draw; without one, only the staves and key signature are drawn (Name the Key). */
  note?: Note | null
  /** When set, the note's sharp or flat comes from the key signature unless the note shows its own sign. */
  keySignature?: KeySignature | null
  /** Called once the music has been drawn, so the answer timer starts when it is visible. */
  onDrawn?: () => void
}

/**
 * Treble and bass staves joined by a brace, with a single crotchet on the clef given by the note.
 * An alto- or tenor-clef note is drawn on a single stave with that clef instead.
 */
export function GrandStaff({ note, keySignature, onDrawn }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const single = note?.clef === 'alto' || note?.clef === 'tenor'

  useLayoutEffect(() => {
    const container = ref.current
    if (!container || width === 0) return

    const scale = Math.min(width / LOGICAL_WIDTH, MAX_SCALE)
    const drawnWidth = LOGICAL_WIDTH - WIDTH_TRIM_PX / scale
    container.replaceChildren()
    const renderer = new Renderer(container, Renderer.Backends.SVG)
    renderer.resize(drawnWidth * scale, (single ? SINGLE_STAVE_LOGICAL_HEIGHT : LOGICAL_HEIGHT) * scale)
    const context = renderer.getContext()
    context.scale(scale, scale)

    const staveWidth = drawnWidth - 30
    const staves: Partial<Record<Clef, Stave>> = single && note
      ? { [note.clef]: new Stave(20, TREBLE_Y, staveWidth).addClef(note.clef) }
      : {
          treble: new Stave(20, TREBLE_Y, staveWidth).addClef('treble'),
          bass: new Stave(20, BASS_Y, staveWidth).addClef('bass'),
        }
    for (const stave of Object.values(staves)) {
      // VexFlow places the key signature's sharps and flats to suit the stave's clef.
      if (keySignature) stave.addKeySignature(vexflowKey(keySignature))
      stave.setContext(context).draw()
    }
    if (staves.treble && staves.bass) {
      new StaveConnector(staves.treble, staves.bass).setType('brace').setContext(context).draw()
      new StaveConnector(staves.treble, staves.bass).setType('singleLeft').setContext(context).draw()
    }

    if (note) {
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
      const stave = staves[note.clef]
      if (stave) Formatter.FormatAndDraw(context, stave, [staveNote])
    }

    onDrawn?.()
  }, [ref, width, note, single, keySignature, onDrawn])

  const label = !note
    ? 'Key signature on the grand staff'
    : single
      ? `Note on the ${note.clef} stave`
      : 'Note on the grand staff'
  return <div ref={ref} className="grand-staff" role="img" aria-label={label} />
}
