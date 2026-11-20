import { useRegisterSW } from 'virtual:pwa-register/react'

/** Offers to reload when a new version has been deployed, rather than reloading mid-test. */
export function UpdatePrompt() {
  const {
    needRefresh: [needRefresh],
    updateServiceWorker,
  } = useRegisterSW()

  if (!needRefresh) return null
  return (
    <p className="banner update" role="status">
      A new version is available.{' '}
      <button type="button" className="link" onClick={() => updateServiceWorker(true)}>
        Reload
      </button>
    </p>
  )
}
