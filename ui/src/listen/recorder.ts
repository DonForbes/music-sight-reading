// Listens to a piece being played: every HOP_SECONDS it turns the latest moment of microphone input
// into a chroma frame. Everything happens in the browser: no audio is recorded or sent anywhere,
// only these frames are kept, for scoring, until the next take.
import { describeMicrophoneError, listeningContext, Microphone, MicrophoneError } from '../pitch/microphone'
import { ChromaAnalyser, type ChromaFrame, HOP_SECONDS, WINDOW_SIZE } from './chroma'

export class Recorder {
  readonly frames: ChromaFrame[] = []
  private stream: MediaStream | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private timer: ReturnType<typeof setInterval> | undefined
  private stopped = false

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
    const context = listeningContext()
    if (context.state === 'suspended') await context.resume().catch(() => undefined)
    const analyser = context.createAnalyser()
    analyser.fftSize = WINDOW_SIZE
    this.source = context.createMediaStreamSource(this.stream)
    this.source.connect(analyser)
    const chroma = new ChromaAnalyser(context.sampleRate)
    const samples = new Float32Array(WINDOW_SIZE)
    const started = context.currentTime
    this.timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples)
      this.frames.push(chroma.frame(samples, context.currentTime - started))
    }, HOP_SECONDS * 1000)
  }

  /** Seconds listened so far. */
  get seconds(): number {
    return this.frames.length * HOP_SECONDS
  }

  stop(): void {
    this.stopped = true
    this.release()
  }

  private release(): void {
    clearInterval(this.timer)
    this.source?.disconnect()
    this.stream?.getTracks().forEach((track) => track.stop())
    this.source = null
    this.stream = null
  }
}
