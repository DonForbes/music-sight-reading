import { useCallback, useEffect, useRef, useState } from 'react'
import { Microphone, MicrophoneError } from './microphone'
import { NoteListener } from './noteListener'

export type ListenStatus = 'off' | 'starting' | 'listening' | 'suspended' | 'error'

// Meter and readout updates per second; the detector itself runs every animation frame.
const DISPLAY_INTERVAL_MS = 100

/** A 0–1 meter reading for an RMS level, over a 60 dB range. */
function meterLevel(rms: number): number {
  return rms > 0 ? Math.min(1, Math.max(0, (20 * Math.log10(rms) + 60) / 60)) : 0
}

/**
 * Listens for notes played on an instrument while `enabled`. Call `arm` when a question is shown;
 * `onNote` then receives the MIDI number of the next note played, once.
 */
export function useNoteListener(enabled: boolean, onNote: (midi: number) => void) {
  const [status, setStatus] = useState<Exclude<ListenStatus, 'starting'>>('off')
  const [error, setError] = useState<string | null>(null)
  const [level, setLevel] = useState(0)
  const [heard, setHeard] = useState<number | null>(null)
  const listener = useRef<NoteListener | null>(null)
  const microphone = useRef<Microphone | null>(null)
  const onNoteRef = useRef(onNote)
  listener.current ??= new NoteListener()

  useEffect(() => {
    onNoteRef.current = onNote
  }, [onNote])

  useEffect(() => {
    if (!enabled) return
    let shownAt = 0
    const mic = new Microphone((frame) => {
      const result = listener.current!.push(frame)
      if (result.accepted !== null) onNoteRef.current(result.accepted)
      if (frame.time - shownAt >= DISPLAY_INTERVAL_MS) {
        shownAt = frame.time
        setLevel(meterLevel(frame.rms))
        setHeard(result.heard)
      }
    }, (suspended) => setStatus(suspended ? 'suspended' : 'listening'))
    microphone.current = mic
    mic.start().then(
      () => setStatus(mic.suspended ? 'suspended' : 'listening'),
      (e) => {
        setStatus('error')
        setError(e instanceof MicrophoneError ? e.message : 'Could not start the microphone.')
      },
    )
    return () => {
      mic.stop()
      microphone.current = null
      setStatus('off')
      setError(null)
      setLevel(0)
      setHeard(null)
    }
  }, [enabled])

  const arm = useCallback(() => listener.current!.arm(), [])
  const disarm = useCallback(() => listener.current!.disarm(), [])
  const resume = useCallback(async () => {
    await microphone.current?.resume()
    if (microphone.current && !microphone.current.suspended) setStatus('listening')
  }, [])

  // Status is 'off' from when listening is turned on until the microphone answers.
  return { status: enabled && status === 'off' ? 'starting' : status, error, level, heard, arm, disarm, resume }
}
