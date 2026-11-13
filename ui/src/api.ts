// Typed client for the backend REST API (served under /api).

export type Scope =
  | 'bass_treble'
  | 'bass'
  | 'treble'
  | 'great_octave'
  | 'small_octave'
  | 'one_lined_octave'
  | 'two_lined_octave'
  | 'all'

export type Letter = 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G'
export type Accidental = 'natural' | 'sharp' | 'flat'
export type Clef = 'treble' | 'bass'

export interface Settings {
  numQuestions: number
  scope: Scope
  includeSharps: boolean
  includeFlats: boolean
  questionTimeoutSeconds: number
  historyRetentionDays: number
  gradeLevel: number
}

export interface Note {
  letter: Letter
  accidental: Accidental
  octave: number
  clef: Clef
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
}

export interface LoginResult {
  userId: string
  userName: string
  settings: Settings
  returningUser: boolean
  lastSeenAt: string | null
  hasHistory: boolean
}

export interface TestSession {
  testId: string
  startedAt: string
  questionTimeoutSeconds: number
  includeSharps: boolean
  includeFlats: boolean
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

export interface HistoryResponse {
  userName: string
  points: HistoryPoint[]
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
  great_octave: 'Great octave (C2–B2)',
  small_octave: 'Small octave (C3–B3)',
  one_lined_octave: 'One-lined octave (C4–B4)',
  two_lined_octave: 'Two-lined octave (C5–B5)',
  all: 'All – 4 octaves (C2–B5)',
}

/** Thrown for any non-2xx response; `status === 404` means the user's session has expired. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    const detail = payload?.detail
    const message = typeof detail === 'string' ? detail : `Request failed (${response.status})`
    throw new ApiError(response.status, message)
  }
  return (await response.json()) as T
}

const user = (userId: string) => `/users/${encodeURIComponent(userId)}`

export const api = {
  login: (userName: string) => request<LoginResult>('POST', '/login', { userName }),
  updateSettings: (userId: string, settings: Settings) =>
    request<Settings>('PUT', `${user(userId)}/settings`, settings),
  startTest: (userId: string) => request<TestSession>('POST', `${user(userId)}/tests`),
  submitAnswer: (userId: string, testId: string, questionIndex: number, answer: Answer, elapsedMs: number) =>
    request<AnswerResult>('POST', `${user(userId)}/tests/${encodeURIComponent(testId)}/answers`, {
      questionIndex,
      answer,
      elapsedMs: Math.round(elapsedMs),
    }),
  abandonTest: (userId: string, testId: string) =>
    request<TestResult>('POST', `${user(userId)}/tests/${encodeURIComponent(testId)}/abandon`),
  history: (userId: string) => request<HistoryResponse>('GET', `${user(userId)}/history`),
}

const ACCIDENTAL_SYMBOL: Record<Accidental, string> = { natural: '', sharp: '♯', flat: '♭' }

export function answerLabel(answer: Answer): string {
  return answer.letter + ACCIDENTAL_SYMBOL[answer.accidental]
}

export function keySignatureLabel(key: KeySignature): string {
  return `${answerLabel({ letter: key.tonic, accidental: key.tonicAccidental })} ${key.mode}`
}

export function noteLabel(note: Note): string {
  return `${answerLabel(note)}${note.octave}`
}
