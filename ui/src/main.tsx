import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { applyMode, loadMode } from './theme'

// Before the first render, so the page doesn't flash in the wrong colours.
applyMode(loadMode())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
