import { useState, type FormEvent } from 'react'

interface Props {
  onLogin: (name: string) => Promise<void>
}

export function Login({ onLogin }: Props) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onLogin(name.trim())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Login failed')
      setBusy(false)
    }
  }

  return (
    <main className="screen login">
      <h1>Sight Reading</h1>
      <p className="muted">Learn to name notes on the stave, against the clock.</p>
      <form onSubmit={submit} className="stack">
        <label htmlFor="name">Your name</label>
        <input
          id="name"
          autoFocus
          autoComplete="username"
          maxLength={50}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button type="submit" className="primary" disabled={busy || name.trim() === ''}>
          {busy ? 'Logging in…' : 'Login'}
        </button>
        {error && <p className="error">{error}</p>}
      </form>
    </main>
  )
}
