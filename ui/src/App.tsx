import { useCallback, useEffect, useState } from 'react'
import {
  api,
  ApiError,
  NetworkError,
  type AuthConfig,
  type KeySignatureChoice,
  type KeyTestResult,
  type LoginResult,
  type Settings,
  type TestResult,
} from './api'
import { Game } from './components/Game'
import { Header } from './components/Header'
import { History, type HistoryGame } from './components/History'
import { Home } from './components/Home'
import { KeyGame } from './components/KeyGame'
import { KeyResults } from './components/KeyResults'
import { Login } from './components/Login'
import { Results } from './components/Results'
import { SettingsDialog } from './components/SettingsDialog'
import { SightReading } from './components/SightReading'
import { UpdatePrompt } from './components/UpdatePrompt'
import { applyMode, loadMode, type Mode } from './theme'

type Screen =
  | { name: 'home' }
  | { name: 'game'; run: number }
  | { name: 'results'; result: TestResult }
  | { name: 'key-game'; run: number }
  | { name: 'key-results'; result: KeyTestResult; choices: KeySignatureChoice[] }
  | { name: 'history'; game?: HistoryGame }
  | { name: 'sight-reading' }

/** Google sign-in failures come back as /?login_error=…; show the message once and tidy the URL. */
function takeLoginError(): string | null {
  const params = new URLSearchParams(window.location.search)
  const message = params.get('login_error')
  if (message !== null) window.history.replaceState(null, '', window.location.pathname)
  return message
}

export default function App() {
  // undefined while checking the session cookie, null when signed out.
  const [user, setUser] = useState<LoginResult | null | undefined>(undefined)
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null)
  const [screen, setScreen] = useState<Screen>({ name: 'home' })
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [mode, setModeState] = useState<Mode>(loadMode)
  const [error, setError] = useState<string | null>(takeLoginError)

  useEffect(() => {
    api.me().then(setUser, (e) => {
      setUser(null)
      if (e instanceof NetworkError) setError(e.message)
    })
    api.authConfig().then(setAuthConfig, () => undefined)
  }, [])

  const setMode = useCallback((next: Mode) => {
    applyMode(next)
    setModeState(next)
  }, [])

  const login = useCallback(async (userName: string, password: string) => {
    setUser(await api.passwordLogin(userName, password))
    setScreen({ name: 'home' })
    setError(null)
  }, [])

  const guestLogin = useCallback(async () => {
    setUser(await api.guestLogin())
    setScreen({ name: 'home' })
    setError(null)
  }, [])

  const logout = useCallback(async () => {
    await api.logout().catch(() => undefined)
    setUser(null)
  }, [])

  // 401: the session cookie expired or was cleared; 404: the account closed after the history
  // retention period. Either way the user has to sign in again.
  const handleError = useCallback((e: unknown) => {
    if (e instanceof ApiError && (e.status === 401 || e.status === 404)) {
      setUser(null)
      setError(e.status === 401 ? 'Your session has expired, please sign in again.' : e.message)
    } else {
      setError(e instanceof Error ? e.message : 'Something went wrong')
    }
    setScreen({ name: 'home' })
  }, [])

  if (user === undefined) return <p className="muted center">Loading…</p>

  if (!user) {
    return (
      <>
        <UpdatePrompt />
        {error && <p className="banner">{error}</p>}
        <Login config={authConfig} onLogin={login} onGuest={guestLogin} />
      </>
    )
  }

  async function saveSettings(settings: Settings) {
    if (!user) return
    try {
      const saved = await api.updateSettings(settings)
      setUser({ ...user, settings: saved })
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.status === 404)) handleError(e)
      throw e
    }
  }

  const home = () => setScreen({ name: 'home' })
  const play = () => setScreen({ name: 'game', run: Date.now() })
  const history = () => setScreen({ name: 'history' })
  const playKeys = () => setScreen({ name: 'key-game', run: Date.now() })
  const sightReading = () => setScreen({ name: 'sight-reading' })

  return (
    <>
      <Header userName={user.userName} onHome={home} onSettings={() => setSettingsOpen(true)} />
      <UpdatePrompt />
      {error && (
        <p className="banner" role="alert">
          {error}{' '}
          <button type="button" className="link" onClick={() => setError(null)}>
            Dismiss
          </button>
        </p>
      )}
      <main className="content">
        {screen.name === 'home' && (
          <Home
            returningUser={user.returningUser}
            hasHistory={user.hasHistory}
            onPlay={play}
            onNameTheKey={playKeys}
            onSightReading={sightReading}
            onHistory={history}
            onLogout={logout}
            onError={handleError}
          />
        )}
        {screen.name === 'game' && (
          <Game
            key={screen.run}
            onComplete={(result) => {
              if (result.recorded) setUser({ ...user, hasHistory: true })
              setScreen({ name: 'results', result })
            }}
            onQuit={home}
            onError={handleError}
          />
        )}
        {screen.name === 'sight-reading' && (
          <SightReading
            grade={user.settings.gradeLevel}
            strictness={user.settings.scoringStrictness ?? 'standard'}
            onHome={home}
            onError={handleError}
          />
        )}
        {screen.name === 'results' && <Results result={screen.result} onPlay={play} onHistory={history} />}
        {screen.name === 'key-game' && (
          <KeyGame
            key={screen.run}
            onComplete={(result, choices) => {
              if (result.recorded) setUser({ ...user, hasHistory: true })
              setScreen({ name: 'key-results', result, choices })
            }}
            onQuit={home}
            onError={handleError}
          />
        )}
        {screen.name === 'key-results' && (
          <KeyResults
            result={screen.result}
            choices={screen.choices}
            onPlay={playKeys}
            onHistory={() => setScreen({ name: 'history', game: 'keys' })}
          />
        )}
        {screen.name === 'history' && (
          <History initialGame={screen.game} onHome={home} onPlay={play} onError={handleError} />
        )}
      </main>
      <SettingsDialog
        open={settingsOpen}
        settings={user.settings}
        guest={user.guest}
        mode={mode}
        onSave={saveSettings}
        onModeChange={setMode}
        onClose={() => setSettingsOpen(false)}
      />
    </>
  )
}
