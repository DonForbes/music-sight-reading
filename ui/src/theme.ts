export type Mode = 'system' | 'light' | 'dark'

export const MODE_LABELS: Record<Mode, string> = { system: 'System default', light: 'Light', dark: 'Dark' }

// A per-device display preference, so it lives in the browser rather than the user's workflow.
const MODE_KEY = 'sight-reading-mode'

export function loadMode(): Mode {
  const stored = localStorage.getItem(MODE_KEY)
  return stored === 'light' || stored === 'dark' ? stored : 'system'
}

/** Applies the mode to the page (see the colour variables in index.css) and remembers it. */
export function applyMode(mode: Mode) {
  if (mode === 'system') {
    delete document.documentElement.dataset.theme
    localStorage.removeItem(MODE_KEY)
  } else {
    document.documentElement.dataset.theme = mode
    localStorage.setItem(MODE_KEY, mode)
  }
}
