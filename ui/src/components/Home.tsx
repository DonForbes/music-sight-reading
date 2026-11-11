interface Props {
  returningUser: boolean
  hasHistory: boolean
  onPlay: () => void
  onHistory: () => void
  onLogout: () => void
}

export function Home({ returningUser, hasHistory, onPlay, onHistory, onLogout }: Props) {
  return (
    <section className="screen home stack">
      <p className="muted">{returningUser ? 'Welcome back! Ready for another round?' : 'Welcome! Ready to start?'}</p>
      <button type="button" className="primary big" onClick={onPlay}>
        Play: Name the note
      </button>
      {hasHistory && (
        <button type="button" className="secondary big" onClick={onHistory}>
          Historical results summary
        </button>
      )}
      <button type="button" className="link" onClick={onLogout}>
        Not you? Switch user
      </button>
    </section>
  )
}
