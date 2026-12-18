// Typed client for the backend REST API (served under /api).
import type { Strictness } from './listen/score'
import { octaveOf } from './pitch/midi'

export type { Strictness }

export type Scope =
  | 'bass_treble'
  | 'bass'
  | 'treble'
  | 'alto'
  | 'tenor'
  | 'great_octave'
  | 'small_octave'
  | 'one_lined_octave'
  | 'two_lined_octave'
  | 'all'

export type Letter = 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G'
export type Accidental = 'natural' | 'sharp' | 'flat'
export type Clef = 'treble' | 'bass' | 'alto' | 'tenor'

export interface Settings {
  numQuestions: number
  scope: Scope
  includeSharps: boolean
  includeFlats: boolean
  /** Random sharps, flats and naturals drawn beside some notes, on top of any key signature. */
  includeAccidentals: boolean
  questionTimeoutSeconds: number
  historyRetentionDays: number
  gradeLevel: number
  /** A note played on an instrument must be in the written octave, not just have the right name. */
  requireOctave: boolean
  /** How strictly a sight-reading piece the app listened to is scored. */
  scoringStrictness: Strictness
}

export interface Note {
  letter: Letter
  accidental: Accidental
  octave: number
  clef: Clef
  /** The sign drawn beside the note, overriding the key signature; null for no sign. */
  shownAccidental?: Accidental | null
}

export interface KeySignature {
  tonic: Letter
  tonicAccidental: Accidental
  mode: 'major' | 'minor'
  /** Number of sharps when positive, flats when negative. */
  fifths: number
}

export interface Answer {
  letter: Letter
  accidental: Accidental
  /** Set when the note was played on an instrument and heard through the microphone. */
  playedMidi?: number | null
}

export interface LoginResult {
  userId: string
  userName: string
  settings: Settings
  returningUser: boolean
  lastSeenAt: string | null
  hasHistory: boolean
  /** Guest accounts belong to one device and always keep history for 48 hours. */
  guest: boolean
}

export interface AuthConfig {
  googleEnabled: boolean
  minPasswordLength: number
}

export interface TestSession {
  testId: string
  startedAt: string
  questionTimeoutSeconds: number
  includeSharps: boolean
  includeFlats: boolean
  includeAccidentals: boolean
  requireOctave: boolean
  keySignature: KeySignature | null
  questions: { index: number; note: Note }[]
}

export interface AnsweredQuestion {
  index: number
  note: Note
  answer: Answer
  correct: boolean
  elapsedMs: number
}

export interface TestResult {
  testId: string
  startedAt: string
  completedAt: string
  outcome: 'completed' | 'timed_out' | 'abandoned'
  totalQuestions: number
  questions: AnsweredQuestion[]
  accuracy: number
  averageTimeMs: number
  recorded: boolean
}

// ----- Name the Key -----

/** One answer button: a key signature and the keys it is at the player's grade or below (major first). */
export interface KeySignatureChoice {
  fifths: number
  keys: KeySignature[]
}

export interface KeyQuestion {
  index: number
  /** The key whose signature is shown; any key with the same signature is the right answer. */
  key: KeySignature
}

export interface KeyTestSession {
  testId: string
  startedAt: string
  questionTimeoutSeconds: number
  /** In the order to show them: no signature, then sharps, then flats. */
  choices: KeySignatureChoice[]
  questions: KeyQuestion[]
}

export interface AnsweredKeyQuestion {
  index: number
  key: KeySignature
  answerFifths: number
  correct: boolean
  elapsedMs: number
}

export interface KeyTestResult {
  testId: string
  startedAt: string
  completedAt: string
  outcome: 'completed' | 'timed_out' | 'abandoned'
  totalQuestions: number
  questions: AnsweredKeyQuestion[]
  accuracy: number
  averageTimeMs: number
  recorded: boolean
}

export interface KeyAnswerResult {
  questionIndex: number
  correct: boolean
  correctFifths: number
  testComplete: boolean
  result: KeyTestResult | null
}

/** The keys a signature is at the player's grade, e.g. "G major · E minor" ("" if it isn't a choice). */
export function keysFor(choices: KeySignatureChoice[], fifths: number): string {
  const choice = choices.find((c) => c.fifths === fifths)
  return choice ? choice.keys.map(keySignatureLabel).join(' · ') : ''
}

export interface AnswerResult {
  questionIndex: number
  correct: boolean
  correctAnswer: Answer
  testComplete: boolean
  result: TestResult | null
}

export interface HistoryPoint {
  periodStart: string
  granularity: 'test' | 'day' | 'week'
  tests: number
  questionsAnswered: number
  accuracy: number
  averageTimeMs: number
}

/** A scored sight-reading performance the user submitted. Scores are 0 to 1. */
export interface SightReadingResult {
  recordedAt: string
  name: string
  runId: string
  grade: number
  title: string | null
  score: number
  noteAccuracy: number
  timingAccuracy: number
  strictness: Strictness
}

export interface SightReadingSubmission {
  name: string
  runId: string
  score: number
  noteAccuracy: number
  timingAccuracy: number
  strictness: Strictness
}

export interface HistoryResponse {
  userName: string
  points: HistoryPoint[]
  /** Oldest first. */
  sightReading: SightReadingResult[]
  /** Name the Key tests, as points is for Name the Note. */
  keyPoints: HistoryPoint[]
}

/** A test game's totals: Name the Note or Name the Key. */
export interface GameTotals {
  tests: number
  questionsAnswered: number
  accuracy: number
  averageTimeMs: number
}

export interface SightReadingTotals {
  submissions: number
  /** 0 to 1. */
  averageScore: number
  /** 0 to 1. */
  bestScore: number
}

/** The home screen's summary: each game's totals, and the streak over every game. */
export interface Summary {
  notes: GameTotals
  keys: GameTotals
  sightReading: SightReadingTotals
  /** Consecutive local days with any practice (a recorded test, or a submitted sight-reading
   * score); 0 once a whole day is missed. */
  currentStreak: number
  maxStreak: number
  /** Local date (YYYY-MM-DD) of the latest practice. */
  lastPlayedOn: string | null
}

export type PieceStatus = 'composing' | 'ready' | 'failed' | 'expired'

/** A sight-reading piece the user was shown in the last 7 days (newest first from /me/tunes); no MusicXML. */
export interface Tune {
  name: string
  runId: string
  grade: number
  createdAt: string
  status: PieceStatus
  title: string | null
  timeSignature: string | null
  bars: number | null
  expiresAt: string | null
  shownAt: string | null
}

/** A piece written by the composer. musicxml is set once status is 'ready'. */
export interface Piece {
  name: string
  runId: string
  grade: number
  status: PieceStatus
  createdAt: string
  expiresAt: string | null
  title: string | null
  timeSignature: string | null
  bars: number | null
  musicxml: string | null
  error: string | null
}

export const SETTINGS_LIMITS = {
  numQuestions: { min: 3, max: 20 },
  questionTimeoutSeconds: { min: 180, max: 1000 },
  historyRetentionDays: { min: 1, max: 90 },
} as const

export const GRADE_LEVELS = [1, 2, 3, 4, 5, 6, 7, 8] as const

export const SCOPE_LABELS: Record<Scope, string> = {
  bass_treble: 'Bass + treble (G2–F5)',
  bass: 'Bass, G to C (G2–C4)',
  treble: 'Treble, C to F (C4–F5)',
  alto: 'Alto (F3–G4)',
  tenor: 'Tenor (D3–E4)',
  great_octave: 'Great octave (C2–B2)',
  small_octave: 'Small octave (C3–B3)',
  one_lined_octave: 'One-lined octave (C4–B4)',
  two_lined_octave: 'Two-lined octave (C5–B5)',
  all: 'All – 4 octaves (C2–B5)',
}

/**
 * Thrown for any non-2xx response. `status` 401 means the user is not signed in and 404 that
 * their account was closed; either way they must sign in again.
 */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Thrown when the request never reached the server: the device is offline or the server is down. */
export class NetworkError extends Error {
  constructor() {
    super(navigator.onLine ? 'Could not reach the server, please try again.' : "You're offline. Connect to the internet to practise.")
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new NetworkError()
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    const detail = payload?.detail
    const message = typeof detail === 'string' ? detail : `Request failed (${response.status})`
    throw new ApiError(response.status, message)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

const GUEST_DEVICE_KEY = 'sight-reading-guest-device'

/** This device's guest ID: 128 random bits in hex, created on first use and kept in local storage. */
export function guestDeviceId(): string {
  let id = localStorage.getItem(GUEST_DEVICE_KEY)
  if (!id || !/^[0-9a-f]{32}$/.test(id)) {
    const bytes = crypto.getRandomValues(new Uint8Array(16))
    id = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
    localStorage.setItem(GUEST_DEVICE_KEY, id)
  }
  return id
}

/** Starts Google sign-in: a full-page navigation, which returns to the app signed in. */
export const GOOGLE_SIGN_IN_URL = '/api/auth/google/login'

export const api = {
  authConfig: () => request<AuthConfig>('GET', '/auth/config'),
  passwordLogin: (userName: string, password: string) =>
    request<LoginResult>('POST', '/auth/password', { userName, password }),
  guestLogin: () => request<LoginResult>('POST', '/auth/guest', { deviceId: guestDeviceId() }),
  logout: () => request<void>('POST', '/auth/logout'),
  me: () => request<LoginResult>('GET', '/me'),
  updateSettings: (settings: Settings) => request<Settings>('PUT', '/me/settings', settings),
  // getTimezoneOffset() counts minutes west of UTC; the API wants minutes east.
  startTest: () => request<TestSession>('POST', '/me/tests', { utcOffsetMinutes: -new Date().getTimezoneOffset() }),
  submitAnswer: (testId: string, questionIndex: number, answer: Answer, elapsedMs: number) =>
    request<AnswerResult>('POST', `/me/tests/${encodeURIComponent(testId)}/answers`, {
      questionIndex,
      answer,
      elapsedMs: Math.round(elapsedMs),
    }),
  abandonTest: (testId: string) => request<TestResult>('POST', `/me/tests/${encodeURIComponent(testId)}/abandon`),
  startKeyTest: () =>
    request<KeyTestSession>('POST', '/me/key-tests', { utcOffsetMinutes: -new Date().getTimezoneOffset() }),
  submitKeyAnswer: (testId: string, questionIndex: number, fifths: number, elapsedMs: number) =>
    request<KeyAnswerResult>('POST', `/me/key-tests/${encodeURIComponent(testId)}/answers`, {
      questionIndex,
      fifths,
      elapsedMs: Math.round(elapsedMs),
    }),
  abandonKeyTest: (testId: string) =>
    request<KeyTestResult>('POST', `/me/key-tests/${encodeURIComponent(testId)}/abandon`),
  history: () => request<HistoryResponse>('GET', '/me/history'),
  summary: () => request<Summary>('GET', '/me/summary'),
  tunes: () => request<Tune[]>('GET', '/me/tunes'),
  // An unseen piece from the shared cache, or a new one (status 'composing') to poll with openTune().
  newTune: () => request<Piece>('POST', '/me/tunes/new'),
  openTune: (piece: { name: string; runId: string }) =>
    request<Piece>('POST', '/me/tunes/open', { name: piece.name, runId: piece.runId }),
  // Keeps a scored performance of one of the user's pieces.
  // With the time zone, so the submission counts towards the streak on the player's local day.
  submitScore: (submission: SightReadingSubmission) =>
    request<SightReadingResult>('POST', '/me/tunes/score', {
      ...submission,
      utcOffsetMinutes: -new Date().getTimezoneOffset(),
    }),
}

const ACCIDENTAL_SYMBOL: Record<Accidental, string> = { natural: '', sharp: '♯', flat: '♭' }

export function answerLabel(answer: Answer): string {
  return answer.letter + ACCIDENTAL_SYMBOL[answer.accidental]
}

/** An answer as given: played notes include the octave they were played in, e.g. "C♯5". */
export function answerText(answer: Answer): string {
  if (answer.playedMidi == null) return answerLabel(answer)
  return answerLabel(answer) + octaveOf(answer.letter, answer.accidental, answer.playedMidi)
}

export function keySignatureLabel(key: KeySignature): string {
  return `${answerLabel({ letter: key.tonic, accidental: key.tonicAccidental })} ${key.mode}`
}

export function noteLabel(note: Note): string {
  return `${answerLabel(note)}${note.octave}`
}
