import { loadToolkit } from '../score/toolkit'
import type { Note } from './piano'

/** Decodes base64, as Verovio returns its MIDI. */
export function base64ToBytes(base64: string): Uint8Array {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
  return bytes
}

/** A score's notes, and the tempo they are timed at. */
export interface ScoreNotes {
  notes: Note[]
  /** Beats per minute, as the score marks it (the first marking). */
  bpm: number
}

/**
 * The notes of a MusicXML score: Verovio writes it as MIDI, at the tempo the score marks, and
 * @tonejs/midi reads the notes back out with their times in seconds. Both are loaded when first
 * needed (Verovio is shared with the score on screen).
 */
export async function scoreNotes(musicxml: string): Promise<ScoreNotes> {
  const [toolkit, { Midi }] = await Promise.all([loadToolkit(), import('@tonejs/midi')])
  if (!toolkit.loadData(musicxml)) throw new Error('The music could not be read.')
  const midi = new Midi(base64ToBytes(toolkit.renderToMIDI()))
  const notes = midi.tracks.flatMap((track) =>
    track.notes.map(({ midi: pitch, time, duration, velocity }) => ({ midi: pitch, time, duration, velocity })),
  )
  return { notes, bpm: midi.header.tempos[0]?.bpm ?? 120 }
}
