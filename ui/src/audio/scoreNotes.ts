import { loadToolkit } from '../score/toolkit'
import type { Note } from './piano'

/** Decodes base64, as Verovio returns its MIDI. */
export function base64ToBytes(base64: string): Uint8Array {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
  return bytes
}

/**
 * The notes of a MusicXML score: Verovio writes it as MIDI, at the tempo the score marks, and
 * @tonejs/midi reads the notes back out with their times in seconds. Both are loaded when first
 * needed (Verovio is shared with the score on screen).
 */
export async function scoreNotes(musicxml: string): Promise<Note[]> {
  const [toolkit, { Midi }] = await Promise.all([loadToolkit(), import('@tonejs/midi')])
  if (!toolkit.loadData(musicxml)) throw new Error('The music could not be read.')
  const midi = new Midi(base64ToBytes(toolkit.renderToMIDI()))
  return midi.tracks.flatMap((track) =>
    track.notes.map(({ midi: pitch, time, duration, velocity }) => ({ midi: pitch, time, duration, velocity })),
  )
}
