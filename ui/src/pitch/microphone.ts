// Reads the microphone and reports the pitch of what it hears, once per animation frame.
// Everything happens in the browser: no audio is recorded or sent anywhere.
import { PitchDetector } from 'pitchy'
import type { Frame } from './noteListener'

// About 85 ms at 48 kHz: several periods of the lowest note asked for, C2 at 65 Hz.
const WINDOW_SIZE = 4096

export class MicrophoneError extends Error {}

// One context for the page's lifetime. Browsers only let audio start during a click or tap
// (Firefox and Safari strictly so), so it is created or resumed from the click that turns
// listening on, and then reused by every later test.
let sharedContext: AudioContext | null = null

/** Call synchronously from a click or tap handler, before anything is awaited. */
export function unlockAudio(): void {
  if (typeof AudioContext === 'undefined') return
  sharedContext ??= new AudioContext()
  if (sharedContext.state === 'suspended') void sharedContext.resume().catch(() => undefined)
}

/** The page's audio context for listening (see unlockAudio). */
export function listeningContext(): AudioContext {
  sharedContext ??= new AudioContext()
  return sharedContext
}

/** Why the microphone couldn't be opened, in words for the player. */
export function describeMicrophoneError(error: unknown): string {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError')
    return 'Microphone access was refused. Allow it in your browser settings to play to the app.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No microphone was found on this device.'
  if (name === 'NotReadableError') return 'The microphone is in use by another app.'
  return 'Could not start the microphone.'
}

export class Microphone {
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private frame = 0
  private stopped = false
  private readonly onFrame: (frame: Frame) => void
  private readonly onSuspendedChange: (suspended: boolean) => void
  private readonly reportState = () => this.onSuspendedChange(this.suspended)

  /** Whether this browser can use the microphone here (it needs HTTPS, or localhost). */
  static get supported(): boolean {
    return window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof AudioContext !== 'undefined'
  }

  constructor(onFrame: (frame: Frame) => void, onSuspendedChange: (suspended: boolean) => void = () => undefined) {
    this.onFrame = onFrame
    this.onSuspendedChange = onSuspendedChange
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
      throw new MicrophoneError(describeMicrophoneError(e))
    }
    if (this.stopped) {
      this.release()
      return
    }
    sharedContext ??= new AudioContext()
    const context = sharedContext
    this.context = context
    context.addEventListener('statechange', this.reportState)
    const analyser = context.createAnalyser()
    analyser.fftSize = WINDOW_SIZE
    this.source = context.createMediaStreamSource(this.stream)
    this.source.connect(analyser)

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
    this.source?.disconnect()
    this.stream?.getTracks().forEach((track) => track.stop())
    // The shared context stays open, still unlocked, for the next test.
    this.context?.removeEventListener('statechange', this.reportState)
    this.source = null
    this.stream = null
    this.context = null
  }
}
