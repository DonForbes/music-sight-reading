import { useCallback, useState } from 'react'
import { api, ApiError, type LoginResult, type Settings, type TestResult } from './api'
import { Game } from './components/Game'
import { Header } from './components/Header'
import { History } from './components/History'
import { Home } from './components/Home'
import { Login } from './components/Login'
import { Results } from './components/Results'
import { SettingsDialog } from './components/SettingsDialog'
import { applyMode, loadMode, type Mode } from './theme'

type Screen = { name: 'home' } | { name: 'game'; run: number } | { name: 'results'; result: TestResult } | { name: 'history' }

const SESSION_KEY = 'sight-reading-user'

function loadSession(): LoginResult | null {
  const stored = sessionStorage.getItem(SESSION_KEY)
  return stored ? (JSON.parse(stored) as LoginResult) : null
}

export default function App() {
  const [user, setUserState] = useState<LoginResult | null>(loadSession)
  const [screen, setScreen] = useState<Screen>({ name: 'home' })
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [mode, setModeState] = useState<Mode>(loadMode)
  const [error, setError] = useState<string | null>(null)

  const setUser = useCallback((next: LoginResult | null) => {
    if (next) sessionStorage.setItem(SESSION_KEY, JSON.stringify(next))
    else sessionStorage.removeItem(SESSION_KEY)
    setUserState(next)
  }, [])

  const setMode = useCallback((next: Mode) => {
    applyMode(next)
    setModeState(next)
  }, [])

  const login = useCallback(
    async (name: string) => {
      setUser(await api.login(name))
      setScreen({ name: 'home' })
      setError(null)
    },
    [setUser],
  )

  // A 404 means the workflow closed (history retention expired), so send the user back to log in.
  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 404) {
        setUser(null)
        setError('Your session has expired, please log in again.')
      } else {
        setError(e instanceof Error ? e.message : 'Something went wrong')
      }
      setScreen({ name: 'home' })
    },
    [setUser],
  )

  if (!user) {
    return (
      <>
        {error && <p className="banner">{error}</p>}
        <Login onLogin={login} />
      </>
    )
  }

  async function saveSettings(settings: Settings) {
    if (!user) return
    try {
      const saved = await api.updateSettings(user.userId, settings)
      setUser({ ...user, settings: saved })
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) handleError(e)
      throw e
    }
  }

  const home = () => setScreen({ name: 'home' })
  const play = () => setScreen({ name: 'game', run: Date.now() })
  const history = () => setScreen({ name: 'history' })

  return (
    <>
      <Header userName={user.userName} onHome={home} onSettings={() => setSettingsOpen(true)} />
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
            onHistory={history}
            onLogout={() => setUser(null)}
          />
        )}
        {screen.name === 'game' && (
          <Game
            key={screen.run}
            userId={user.userId}
            onComplete={(result) => {
              if (result.recorded) setUser({ ...user, hasHistory: true })
              setScreen({ name: 'results', result })
            }}
            onQuit={home}
            onError={handleError}
          />
        )}
        {screen.name === 'results' && <Results result={screen.result} onHome={home} onHistory={history} />}
        {screen.name === 'history' && (
          <History userId={user.userId} onHome={home} onPlay={play} onError={handleError} />
        )}
      </main>
      <SettingsDialog
        open={settingsOpen}
        settings={user.settings}
        mode={mode}
        onSave={saveSettings}
        onModeChange={setMode}
        onClose={() => setSettingsOpen(false)}
      />
    </>
  )
}
