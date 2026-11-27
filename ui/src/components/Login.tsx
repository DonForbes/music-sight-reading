import { useState, type FormEvent } from 'react'
import { GOOGLE_SIGN_IN_URL, type AuthConfig } from '../api'

interface Props {
  /** Null until loaded; Google sign-in is only offered once the backend says it is configured. */
  config: AuthConfig | null
  onLogin: (userName: string, password: string) => Promise<void>
  onGuest: () => Promise<void>
}

const DEFAULT_MIN_PASSWORD_LENGTH = 5

/** The username from the last password sign-in, remembered by the backend for 30 days. */
function rememberedUserName(): string {
  const value = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith('sight_reading_username='))
    ?.slice('sight_reading_username='.length)
  if (!value) return ''
  try {
    return decodeURIComponent(value)
  } catch {
    return ''
  }
}

export function Login({ config, onLogin, onGuest }: Props) {
  const [userName, setUserName] = useState(rememberedUserName)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const minLength = config?.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH
  const valid = userName.trim() !== '' && !userName.includes('@') && password.length >= minLength

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onLogin(userName.trim(), password)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign-in failed')
      setPassword('')
      setBusy(false)
    }
  }

  async function playAsGuest() {
    setBusy(true)
    setError(null)
    try {
      await onGuest()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign-in failed')
      setBusy(false)
    }
  }

  return (
    <>
      <header className="header login-header">
        <img className="login-header-stave paper" src="/stave-icon.svg" alt="" />
        <h1 className="title">Sight Reading</h1>
        <img className="login-header-stave paper" src="/stave-icon.svg" alt="" />
      </header>
      <main className="screen login">
        <p className="muted">Learn to name notes on the stave, against the clock.</p>
        <form onSubmit={submit} className="stack">
          <div className="login-fields">
            <div className="stack">
              <label htmlFor="username">Username</label>
              <input
                id="username"
                autoFocus={userName === ''}
                autoComplete="username"
                maxLength={50}
                value={userName}
                onChange={(e) => setUserName(e.target.value)}
              />
              {userName.includes('@') && <p className="error small">Usernames cannot contain @.</p>}
              <label htmlFor="password">Password</label>
              <input
                id="password"
                autoFocus={userName !== ''}
                type="password"
                autoComplete="current-password"
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <img className="login-stave paper" src="/stave-g-major.svg" alt="" />
          </div>
          <p className="muted small">
            New here? Choose a username and a password of at least {minLength} characters to create your account. Coming
            back? Use the same username and password as before.
          </p>
          <button type="submit" className="primary" disabled={busy || !valid}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </form>
        {config?.googleEnabled && (
          <>
            <p className="divider muted small">or</p>
            <button type="button" className="secondary" onClick={() => window.location.assign(GOOGLE_SIGN_IN_URL)}>
              Sign in with Google
            </button>
          </>
        )}
        <p className="divider muted small">or</p>
        <button type="button" className="secondary" disabled={busy} onClick={playAsGuest}>
          Play as Guest
        </button>
        <p className="muted small">
          No account needed. Your progress stays on this device and is forgotten after 48 hours without practice.
        </p>
      </main>
    </>
  )
}
