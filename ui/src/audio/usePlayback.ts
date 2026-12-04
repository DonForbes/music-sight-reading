import { useCallback, useEffect, useRef, useState } from 'react'
import { loadPiano, playNotes, startAudio } from './piano'
import { scoreNotes } from './scoreNotes'

export type PlaybackState = 'idle' | 'loading' | 'playing' | 'failed'

interface Session {
  context: AudioContext
  timer?: ReturnType<typeof setTimeout>
}

/**
 * Plays a MusicXML score on the piano, and stops it. Nothing is downloaded until the first time it
 * plays. Playing stops when toggled again, at the end of the piece, or when the component goes.
 */
export function usePlayback(musicxml: string) {
  const [state, setState] = useState<PlaybackState>('idle')
  const session = useRef<Session | null>(null)

  const end = useCallback((ended: Session, next: PlaybackState = 'idle') => {
    if (session.current !== ended) return
    session.current = null
    clearTimeout(ended.timer)
    void ended.context.close().catch(() => undefined)
    setState(next)
  }, [])

  // Stop when the player closes (Finished, or Home).
  useEffect(
    () => () => {
      if (session.current) end(session.current)
    },
    [end],
  )

  const toggle = useCallback(() => {
    if (session.current) {
      end(session.current)
      return
    }
    // Made and started within the tap, or the browser keeps it silent.
    const current: Session = { context: new AudioContext() }
    startAudio(current.context)
    session.current = current
    setState('loading')
    void Promise.all([scoreNotes(musicxml), loadPiano(current.context)]).then(
      ([{ notes }, piano]) => {
        if (session.current !== current) return
        const { context } = current
        const finish = playNotes(context, piano, notes, context.currentTime + 0.1)
        setState('playing')
        current.timer = setTimeout(() => end(current), (finish - context.currentTime) * 1000)
      },
      (error: unknown) => {
        console.warn('Could not play the piece', error)
        end(current, 'failed')
      },
    )
  }, [musicxml, end])

  /** Stops playing, if it is. */
  const stop = useCallback(() => {
    if (session.current) end(session.current)
  }, [end])

  return { state, toggle, stop }
}
