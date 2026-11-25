import { useEffect } from 'react'

/**
 * Keeps the screen on while `active`. The browser drops the lock whenever the page is hidden, so it
 * is requested again each time the page becomes visible. Does nothing where the Screen Wake Lock
 * API is missing (older iOS) or the request is refused (e.g. battery saver).
 */
export function useWakeLock(active: boolean) {
  useEffect(() => {
    if (!active || !('wakeLock' in navigator)) return
    let lock: WakeLockSentinel | null = null
    let cancelled = false

    async function acquire() {
      if (document.visibilityState !== 'visible' || (lock && !lock.released)) return
      try {
        const sentinel = await navigator.wakeLock.request('screen')
        if (cancelled) void sentinel.release()
        else lock = sentinel
      } catch {
        // Refused: the screen just times out as usual.
      }
    }

    void acquire()
    document.addEventListener('visibilitychange', acquire)
    return () => {
      cancelled = true
      document.removeEventListener('visibilitychange', acquire)
      void lock?.release()
    }
  }, [active])
}
