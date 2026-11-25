// Reads the microphone and reports the pitch of what it hears, once per animation frame.
// Everything happens in the browser: no audio is recorded or sent anywhere.
import { PitchDetector } from 'pitchy'
import type { Frame } from './noteListener'

// About 85 ms at 48 kHz: several periods of the lowest note asked for, C2 at 65 Hz.
const WINDOW_SIZE = 4096

export class MicrophoneError extends Error {}

/** Why the microphone couldn't be opened, in words for the player. */
function describe(error: unknown): string {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError')
    return 'Microphone access was refused. Allow it in your browser settings to answer by playing.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No microphone was found on this device.'
  if (name === 'NotReadableError') return 'The microphone is in use by another app.'
  return 'Could not start the microphone.'
}

export class Microphone {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private frame = 0
  private stopped = false
  private readonly onFrame: (frame: Frame) => void

  /** Whether this browser can use the microphone here (it needs HTTPS, or localhost). */
  static get supported(): boolean {
    return window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof AudioContext !== 'undefined'
  }

  constructor(onFrame: (frame: Frame) => void) {
    this.onFrame = onFrame
  }

  /** Opens the microphone, asking permission the first time; throws a MicrophoneError on failure. */
  async start(): Promise<void> {
    if (!Microphone.supported) throw new MicrophoneError("This browser can't use the microphone here.")
    try {
      // The browser's speech processing distorts music, so turn it off.
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      })
    } catch (e) {
      throw new MicrophoneError(describe(e))
    }
    if (this.stopped) {
      this.release()
      return
    }
    const context = new AudioContext()
    this.context = context
    const analyser = context.createAnalyser()
    analyser.fftSize = WINDOW_SIZE
    context.createMediaStreamSource(this.stream).connect(analyser)

    const detector = PitchDetector.forFloat32Array(WINDOW_SIZE)
    // Quiet input is judged by the listener, which also needs the level of quiet frames.
    detector.minVolumeAbsolute = 0
    const samples = new Float32Array(WINDOW_SIZE)
    const tick = () => {
      analyser.getFloatTimeDomainData(samples)
      let sum = 0
      for (const sample of samples) sum += sample * sample
      const [pitch, clarity] = detector.findPitch(samples, context.sampleRate)
      this.onFrame({ time: performance.now(), rms: Math.sqrt(sum / samples.length), pitch, clarity })
      this.frame = requestAnimationFrame(tick)
    }
    this.frame = requestAnimationFrame(tick)
  }

  /** iOS only lets audio start from a tap; until then the context stays suspended. */
  get suspended(): boolean {
    return this.context?.state === 'suspended'
  }

  /** Call from a tap handler to start a suspended context. */
  resume(): Promise<void> {
    return this.context?.resume() ?? Promise.resolve()
  }

  stop(): void {
    this.stopped = true
    this.release()
  }

  private release(): void {
    cancelAnimationFrame(this.frame)
    this.stream?.getTracks().forEach((track) => track.stop())
    void this.context?.close().catch(() => undefined)
    this.stream = null
    this.context = null
  }
}
