import { FileJson, LoaderCircle, Table, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type MutableRefObject } from 'react'
import { api, errorText } from '../api/client'
import type { Claim, Result } from '../api/types'
import { formatDate, languageName, span } from '../lib/format'
import { FILTERS, VERDICTS, type Filter } from '../lib/verdicts'
import { ClaimCard } from './ClaimCard'
import { EvidenceCard } from './EvidenceCard'
import { TimelineBar } from './TimelineBar'
import { useToast } from './Toasts'
import { showPlayer, VideoPlayer, type Seek } from './VideoPlayer'

const TABS = [['claims', 'Timeline Claims'], ['evidence', 'All Evidence'], ['export', 'Export']] as const
type Tab = (typeof TABS)[number][0]

interface Props {
  result: Result
  localUrl: string | null
  seekRef: MutableRefObject<Seek | null>
  onAttach: (file: File) => void
  onClaimChange: (claim: Claim) => void
  onDeleted: () => void
}

export function ResultsView({ result, localUrl, seekRef, onAttach, onClaimChange, onDeleted }: Props) {
  const { video, claims, shots } = result
  const toast = useToast()
  const [tab, setTab] = useState<Tab>('claims')
  const [filter, setFilter] = useState<Filter>('all')
  const [time, setTime] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState('')
  const tabs = useRef<HTMLDivElement>(null)

  const duration = Math.max(1, video.duration_sec ?? 0, ...shots.map((s) => s.end_sec))
  const playing = claims.filter((c) => time > 0 && time >= c.start_sec && time < c.end_sec)
  const activeId = playing.some((c) => c.id === selected) ? selected : playing[0]?.id ?? (time === 0 ? selected : null)
  const visible = claims.filter((c) => FILTERS.find((f) => f.id === filter)!.matches(c.verdict))
  const verdict = video.overall_verdict ? VERDICTS[video.overall_verdict] : null
  const VerdictIcon = verdict?.icon

  const follow = useCallback((seconds: number) => setTime(seconds), [])

  function seek(claim: Claim) {
    setSelected(claim.id)
    if (seekRef.current) seekRef.current(claim.start_sec)
    else setTime(claim.start_sec)
  }

  function selectMarker(claim: Claim) {
    setTab('claims')
    setFilter('all')
    seek(claim)
    requestAnimationFrame(() => document.getElementById(`claim-${claim.id}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
  }

  function moveTab(event: KeyboardEvent) {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (!step) return
    const next = (TABS.findIndex(([id]) => id === tab) + step + TABS.length) % TABS.length
    setTab(TABS[next][0])
    ;(tabs.current?.children[next] as HTMLElement | undefined)?.focus()
  }

  async function run(name: string, action: () => Promise<unknown>, done: () => void) {
    setBusy(name)
    try {
      await action()
      done()
    } catch (error) {
      toast(errorText(error), 'error')
    } finally {
      setBusy('')
    }
  }

  useEffect(() => {
    if (!confirming) return
    const close = (event: globalThis.KeyboardEvent) => event.key === 'Escape' && setConfirming(false)
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [confirming])

  return (
    <div className="grid animate-rise items-start gap-6 md:grid-cols-[minmax(0,280px)_minmax(0,1fr)] lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
      <section id="player" className="min-w-0 scroll-mt-18 space-y-4 tall:md:sticky tall:md:top-20" aria-label="Video">
        <VideoPlayer video={video} localUrl={localUrl} seekRef={seekRef} onTime={follow} onAttach={onAttach} />
        {claims.length > 0 && <TimelineBar claims={claims} duration={duration} time={time} activeId={activeId} onSelect={selectMarker} />}
        <div>
          <h1 className="text-xl font-bold leading-tight [overflow-wrap:anywhere]">{video.title}</h1>
          {verdict && VerdictIcon && (
            <p className={`mt-3 flex items-center gap-2 text-lg font-bold ${verdict.text}`}><VerdictIcon className="size-5 shrink-0" aria-hidden="true" />{verdict.label}</p>
          )}
          {video.overall_summary && <p className="mt-1 text-sm">{video.overall_summary}</p>}
          <p className="mt-2 flex flex-wrap gap-x-3 text-sm text-muted">
            <span>{languageName(video.detected_language)}{video.language_confidence != null && ` (${Math.round(video.language_confidence * 100)}%)`}</span>
            {video.upload_date && <span>Posted {formatDate(video.upload_date)}</span>}
            <span>Checked {formatDate(video.created_at)}</span>
          </p>
        </div>
      </section>

      <section className="min-w-0">
        <div className="flex items-center justify-between gap-2 border-b border-line">
          <div ref={tabs} role="tablist" aria-label="Results" className="flex overflow-x-auto" onKeyDown={moveTab}>
            {TABS.map(([id, label]) => (
              <button key={id} role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls="tab-panel" tabIndex={tab === id ? 0 : -1} onClick={() => setTab(id)} className={`min-h-11 whitespace-nowrap border-b-2 px-3 text-sm font-semibold transition -outline-offset-2 ${tab === id ? 'border-ink' : 'border-transparent text-muted hover:text-ink'}`}>{label}</button>
            ))}
          </div>
          <div className="relative">
            <button className="icon-btn hover:text-false" onClick={() => setConfirming(!confirming)} aria-label="Delete video" aria-expanded={confirming}><Trash2 className="size-5" /></button>
            {confirming && (
              <div role="dialog" aria-label="Confirm deletion" className="panel absolute right-0 top-full z-20 mt-1 w-72 animate-rise p-4 shadow-xl">
                <p className="text-sm">Delete this video with its claims, evidence and chat? This cannot be undone.</p>
                <div className="mt-3 flex gap-2">
                  <button autoFocus className="btn bg-brand text-white" disabled={busy === 'delete'} onClick={() => void run('delete', () => api.remove(video.id), () => { toast('Video deleted'); onDeleted() })}>Delete video</button>
                  <button className="btn btn-quiet" onClick={() => setConfirming(false)}>Keep</button>
                </div>
              </div>
            )}
          </div>
        </div>

        <div key={tab} id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="animate-rise pt-4">
          {tab === 'claims' && (claims.length === 0 ? (
            <p className="panel p-6 text-muted">{video.overall_summary}</p>
          ) : (
            <>
              <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by verdict">
                {FILTERS.map((f) => {
                  const count = claims.filter((c) => f.matches(c.verdict)).length
                  return (
                    <button key={f.id} aria-pressed={filter === f.id} disabled={!count} onClick={() => setFilter(f.id)} className={`min-h-9 pointer-coarse:min-h-11 rounded-full border px-3 text-sm font-semibold transition disabled:opacity-40 ${filter === f.id ? 'border-ink bg-ink text-bg' : 'border-line text-muted enabled:hover:text-ink'}`}>
                      {f.label} <span className="tabular-nums">{count}</span>
                    </button>
                  )
                })}
              </div>
              <div className="mt-4 space-y-4">
                {visible.map((c) => <ClaimCard key={c.id} claim={c} active={c.id === activeId} onSeek={(claim) => { seek(claim); showPlayer() }} onChange={onClaimChange} />)}
              </div>
            </>
          ))}

          {tab === 'evidence' && (claims.some((c) => c.evidence.length) ? (
            <div className="space-y-6">
              {claims.filter((c) => c.evidence.length).map((c) => (
                <section key={c.id}>
                  <h2 className="font-semibold [overflow-wrap:anywhere]"><span className="mr-2 tabular-nums text-muted">{span(c.start_sec, c.end_sec)}</span>{c.claim_text_english}</h2>
                  <div className="mt-2 grid gap-2 2xl:grid-cols-2">{c.evidence.map((e) => <EvidenceCard key={e.id} evidence={e} />)}</div>
                </section>
              ))}
            </div>
          ) : <p className="panel p-6 text-muted">No sources were found for this video.</p>)}

          {tab === 'export' && (
            <div className="max-w-prose">
              <p>Download this analysis for your research. Your transcript corrections{video.event_id ? ` and the event ID ${video.event_id}` : ''} are included.</p>
              <div className="mt-4 flex flex-wrap gap-3">
                {([['json', FileJson, 'Export JSON'], ['csv', Table, 'Export CSV']] as const).map(([format, Icon, label]) => (
                  <button key={format} className="btn btn-quiet" disabled={busy === format} onClick={() => void run(format, () => api.download(video.id, format), () => toast(`${format.toUpperCase()} downloaded`))}>
                    {busy === format ? <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> : <Icon className="size-4" aria-hidden="true" />}{label}
                  </button>
                ))}
              </div>
              <p className="mt-4 text-sm text-muted">JSON holds the full record with every source. CSV has one row per claim.</p>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
