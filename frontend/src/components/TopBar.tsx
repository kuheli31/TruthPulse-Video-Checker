import { History, Moon, Plus, Sun } from 'lucide-react'
import { useState } from 'react'
import type { BackendState } from '../hooks/useBackend'
import { Logo } from './Logo'

const STATES: Record<BackendState, [label: string, dot: string]> = {
  connecting: ['Connecting', 'bg-outdated animate-pulse'],
  waking: ['Waking up', 'bg-outdated animate-pulse'],
  online: ['Server online', 'bg-current-v'],
  degraded: ['Database problem', 'bg-false'],
  offline: ['Server offline', 'bg-false'],
}

interface Props {
  backend: BackendState
  historyOpen: boolean
  onHome: () => void
  onNew: () => void
  onHistory: () => void
}

export function TopBar({ backend, historyOpen, onHome, onNew, onHistory }: Props) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const [label, dot] = STATES[backend]

  function toggleTheme() {
    document.documentElement.classList.toggle('dark', !dark)
    localStorage.setItem('theme', dark ? 'light' : 'dark')
    setDark(!dark)
  }

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-line bg-surface px-2 sm:gap-2 sm:px-4">
      <button className="icon-btn" onClick={onHistory} aria-expanded={historyOpen} aria-label="History" title="History">
        <History className="size-5" />
      </button>
      <button onClick={onHome} className="flex items-center gap-2 rounded-lg px-1 py-1 font-bold tracking-tight" aria-label="TruthPulse Video, back to start">
        <Logo className="size-7" />
        <span className="hidden sm:inline">TruthPulse Video</span>
      </button>
      <div className="ml-auto flex items-center gap-2 pr-1 text-sm text-muted" role="status">
        <span className={`size-2 rounded-full ${dot}`} aria-hidden="true" /><span className="max-[399px]:sr-only">{label}</span>
      </div>
      <button className="icon-btn" onClick={toggleTheme} aria-label={dark ? 'Use light theme' : 'Use dark theme'}>
        {dark ? <Sun className="size-5" /> : <Moon className="size-5" />}
      </button>
      <button className="btn btn-primary min-h-9 px-3" onClick={onNew}>
        <Plus className="size-4" aria-hidden="true" /><span>New<span className="hidden sm:inline"> check</span></span>
      </button>
    </header>
  )
}
