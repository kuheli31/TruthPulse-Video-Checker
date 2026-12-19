import { Check, ChevronDown, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { allLanguages, languageName } from '../lib/format'

interface Props { value: string; onChange: (code: string) => void }

export function LanguageSelect({ value, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLUListElement>(null)

  const options = useMemo(() => {
    if (!open) return []
    const wanted = query.trim().toLowerCase()
    const auto = { code: 'auto', name: 'Auto-detect', native: 'All languages', alias: '' }
    return [auto, ...allLanguages()].filter((l) =>
      !wanted || l.code === wanted || `${l.name} ${l.alias} ${l.native}`.toLowerCase().includes(wanted))
  }, [open, query])

  useEffect(() => {
    if (!open) return
    const close = (event: PointerEvent) => !root.current?.contains(event.target as Node) && setOpen(false)
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  useEffect(() => {
    list.current?.children[active]?.scrollIntoView({ block: 'nearest' })
  }, [active])

  function choose(code: string) {
    onChange(code)
    setOpen(false)
    setQuery('')
    trigger.current?.focus()
  }

  function onKey(event: KeyboardEvent) {
    if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    else if (event.key === 'ArrowDown') { event.preventDefault(); setActive((i) => Math.min(i + 1, options.length - 1)) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); setActive((i) => Math.max(i - 1, 0)) }
    else if (event.key === 'Enter') { event.preventDefault(); if (options[active]) choose(options[active].code) }
  }

  return (
    <div ref={root} className="relative">
      <button
        ref={trigger} id="language" type="button" aria-haspopup="listbox" aria-expanded={open}
        className="field flex items-center justify-between gap-2 text-left" onClick={() => { setOpen(!open); setActive(0) }}
      >
        <span className="truncate">{value === 'auto' ? 'Auto-detect (All Languages)' : languageName(value)}</span>
        <ChevronDown className={`size-4 shrink-0 text-muted transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>
      {open && (
        <div className="panel absolute inset-x-0 top-full z-20 mt-1 animate-rise overflow-hidden shadow-xl">
          <div className="flex items-center gap-2 border-b border-line px-3">
            <Search className="size-4 text-muted" aria-hidden="true" />
            <input
              autoFocus value={query} onChange={(e) => { setQuery(e.target.value); setActive(0) }} onKeyDown={onKey}
              placeholder="Search languages" aria-label="Search languages" role="combobox" aria-expanded="true"
              aria-controls="language-list" aria-activedescendant={options[active] && `lang-${options[active].code}`}
              className="h-11 w-full bg-transparent text-sm outline-none placeholder:text-muted"
            />
          </div>
          <ul ref={list} id="language-list" role="listbox" className="max-h-60 overflow-y-auto p-1">
            {options.map((l, i) => (
              <li
                key={l.code} id={`lang-${l.code}`} role="option" aria-selected={l.code === value}
                onClick={() => choose(l.code)} onPointerMove={() => setActive(i)}
                className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-2 text-sm ${i === active ? 'bg-raised' : ''}`}
              >
                <span>{l.name}</span>
                <span className="truncate text-muted" lang={l.code === 'auto' ? undefined : l.code}>{l.native}</span>
                {l.code === value && <Check className="ml-auto size-4" aria-hidden="true" />}
              </li>
            ))}
            {!options.length && <li className="p-3 text-sm text-muted">No language matches. Auto-detect also covers others.</li>}
          </ul>
        </div>
      )}
    </div>
  )
}
