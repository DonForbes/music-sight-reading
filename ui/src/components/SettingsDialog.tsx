import { useEffect, useRef, useState, type FormEvent } from 'react'
import { GRADE_LEVELS, SCOPE_LABELS, SETTINGS_LIMITS, type Scope, type Settings, type Strictness } from '../api'
import { STRICTNESS_LABELS } from '../listen/score'
import { MODE_LABELS, type Mode } from '../theme'

// Standard Material icons: monitor (system), sun (light) and moon (dark).
const MODE_ICONS: Record<Mode, string> = {
  system:
    'M20 3H4c-1.1 0-2 .9-2 2v11c0 1.1.9 2 2 2h6v2H8v2h8v-2h-2v-2h6c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 13H4V5h16v11z',
  light:
    'M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM2 13h2a1 1 0 0 0 0-2H2a1 1 0 0 0 0 2zm18 0h2a1 1 0 0 0 0-2h-2a1 1 0 0 0 0 2zM11 2v2a1 1 0 0 0 2 0V2a1 1 0 0 0-2 0zm0 18v2a1 1 0 0 0 2 0v-2a1 1 0 0 0-2 0zM5.99 4.58a1 1 0 0 0-1.41 1.41l1.06 1.06a1 1 0 0 0 1.41-1.41L5.99 4.58zm12.37 12.37a1 1 0 0 0-1.41 1.41l1.06 1.06a1 1 0 0 0 1.41-1.41l-1.06-1.06zm1.06-10.96a1 1 0 0 0-1.41-1.41l-1.06 1.06a1 1 0 0 0 1.41 1.41l1.06-1.06zM7.05 18.36a1 1 0 0 0-1.41-1.41l-1.06 1.06a1 1 0 0 0 1.41 1.41l1.06-1.06z',
  dark: 'M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.39 5.39 0 0 1-4.4 2.26 5.4 5.4 0 0 1-3.14-9.8c-.44-.06-.9-.1-1.36-.1z',
}

interface Props {
  open: boolean
  settings: Settings
  /** Guests can't change their history retention. */
  guest: boolean
  mode: Mode
  onSave: (settings: Settings) => Promise<void>
  onModeChange: (mode: Mode) => void
  onClose: () => void
}

export function SettingsDialog({ open, settings, guest, mode, onSave, onModeChange, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState(settings)
  const [draftMode, setDraftMode] = useState(mode)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (open && !element.open) {
      setDraft(settings)
      setDraftMode(mode)
      setError(null)
      element.showModal()
    } else if (!open && element.open) {
      element.close()
    }
  }, [open, settings, mode])

  // A key signature is used whenever sharps or flats are chosen; unticking both turns it off.
  const keySignature = draft.includeSharps || draft.includeFlats
  const update = <K extends keyof Settings>(key: K, value: Settings[K]) => setDraft((d) => ({ ...d, [key]: value }))

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onSave(draft)
      onModeChange(draftMode)
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save settings')
    } finally {
      setBusy(false)
    }
  }

  const numberField = (key: keyof typeof SETTINGS_LIMITS, label: string, unit?: string, disabled = false) => (
    <label className="field">
      <span>
        {label}
        {unit && <small className="muted"> ({unit})</small>}
      </span>
      <input
        type="number"
        required
        min={SETTINGS_LIMITS[key].min}
        max={SETTINGS_LIMITS[key].max}
        value={draft[key]}
        disabled={disabled}
        onChange={(e) => update(key, e.target.valueAsNumber)}
      />
    </label>
  )

  return (
    <dialog ref={dialog} className="settings" onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <h2>Settings</h2>
        <fieldset className="segmented">
          <legend>Mode</legend>
          <div className="segmented-options">
            {(Object.keys(MODE_LABELS) as Mode[]).map((value) => (
              <label key={value}>
                <input
                  type="radio"
                  name="mode"
                  value={value}
                  checked={draftMode === value}
                  onChange={() => setDraftMode(value)}
                />
                <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
                  <path fill="currentColor" d={MODE_ICONS[value]} />
                </svg>
                {MODE_LABELS[value]}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="field">
          <span>Grade level</span>
          <select value={draft.gradeLevel} onChange={(e) => update('gradeLevel', Number(e.target.value))}>
            {GRADE_LEVELS.map((grade) => (
              <option key={grade} value={grade}>
                Grade {grade}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>
            Scoring <small className="muted">(sight-reading pieces)</small>
          </span>
          <select
            value={draft.scoringStrictness ?? 'standard'}
            onChange={(e) => update('scoringStrictness', e.target.value as Strictness)}
          >
            {(Object.entries(STRICTNESS_LABELS) as [Strictness, string][]).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {numberField('numQuestions', 'Number of questions', '3–20')}
        <label className="field">
          <span>Scope</span>
          <select value={draft.scope} onChange={(e) => update('scope', e.target.value as Scope)}>
            {Object.entries(SCOPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={keySignature}
            onChange={(e) => setDraft((d) => ({ ...d, includeSharps: e.target.checked, includeFlats: e.target.checked }))}
          />
          Key signature
        </label>
        {keySignature && (
          <div className="sub-options">
            <label className="check">
              <input
                type="checkbox"
                checked={draft.includeSharps}
                onChange={(e) => update('includeSharps', e.target.checked)}
              />
              Sharps
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={draft.includeFlats}
                onChange={(e) => update('includeFlats', e.target.checked)}
              />
              Flats
            </label>
          </div>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={draft.includeAccidentals}
            onChange={(e) => update('includeAccidentals', e.target.checked)}
          />
          Accidentals <small className="muted">(random ♯, ♭ and ♮ beside notes)</small>
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={draft.requireOctave}
            onChange={(e) => update('requireOctave', e.target.checked)}
          />
          Octave must match <small className="muted">(when playing notes on an instrument)</small>
        </label>
        {numberField('questionTimeoutSeconds', 'Question time-out', 'seconds, 180–1000')}
        {guest
          ? numberField('historyRetentionDays', 'History retention', 'days, fixed at 48 hours for guests', true)
          : numberField('historyRetentionDays', 'History retention', 'days, 1–90')}
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button type="button" className="secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={busy}>
            Save
          </button>
        </div>
      </form>
    </dialog>
  )
}
