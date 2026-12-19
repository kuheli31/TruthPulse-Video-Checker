import { LoaderCircle, MessagesSquare } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api, errorText } from '../api/client'
import type { Claim, Result, VideoStatus } from '../api/types'
import { AnalyzePanel } from '../components/AnalyzePanel'
import { ChatDrawer } from '../components/ChatDrawer'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { HistorySidebar } from '../components/HistorySidebar'
import { ProgressStepper } from '../components/ProgressStepper'
import { ResultsView } from '../components/ResultsView'
import { TopBar } from '../components/TopBar'
import { showPlayer, type Seek } from '../components/VideoPlayer'
import { useBackend } from '../hooks/useBackend'

/** Uploaded files are deleted on the server, so playback uses the copy in this tab. */
const localVideos = new Map<string, string>()

function remember(id: string, file: File) {
  const previous = localVideos.get(id)
  if (previous) URL.revokeObjectURL(previous)
  localVideos.set(id, URL.createObjectURL(file))
}

function ResultSkeleton() {
  return (
    <div className="grid gap-6 md:grid-cols-[minmax(0,280px)_minmax(0,1fr)] lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]" aria-label="Loading" role="status">
      <div className="skeleton h-96" />
      <div className="space-y-4"><div className="skeleton h-11" /><div className="skeleton h-48" /><div className="skeleton h-48" /></div>
    </div>
  )
}

export default function WorkspacePage({ videoId, go }: { videoId: string | null; go: (path: string) => void }) {
  const { state, health, retry } = useBackend()
  const [status, setStatus] = useState<VideoStatus | null>(null)
  const [result, setResult] = useState<Result | null>(null)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [chatOpen, setChatOpen] = useState(() => window.matchMedia('(min-width: 1280px)').matches)
  const [, setAttached] = useState(0)
  const seekRef = useRef<Seek | null>(null)

  useEffect(() => {
    setStatus(null)
    setResult(null)
    setError('')
    if (!videoId) return
    const id = videoId
    let cancelled = false
    let timer = 0
    let failures = 0
    async function poll() {
      try {
        const next = await api.status(id)
        failures = 0
        if (cancelled) return
        if (next.status === 'completed') {
          const data = await api.result(id)
          if (!cancelled) setResult(data)
          return
        }
        setStatus(next)
        if (next.status === 'failed') return
      } catch (e) {
        if (cancelled) return
        // Short network problems and a waking server should not end the wait.
        const permanent = e instanceof ApiError && e.status >= 400 && e.status < 500
        if (permanent || ++failures > 20) return setError(errorText(e))
      }
      timer = window.setTimeout(poll, 2000)
    }
    void poll()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [videoId, reload])

  const accepted = useCallback((id: string, file: File | null) => {
    if (file) remember(id, file)
    go(`/app?video=${id}`)
  }, [go])

  const updateClaim = (claim: Claim) =>
    setResult((r) => r && { ...r, claims: r.claims.map((c) => (c.id === claim.id ? claim : c)) })

  const seek = (seconds: number) => {
    seekRef.current?.(seconds)
    showPlayer()
    if (!window.matchMedia('(min-width: 1280px)').matches) setChatOpen(false)
  }

  const chatReady = !videoId || result !== null

  return (
    <div className="min-h-dvh">
      <TopBar backend={state} historyOpen={historyOpen} onHome={() => go('/')} onNew={() => go('/app')} onHistory={() => setHistoryOpen(true)} />
      {state === 'waking' && (
        <div role="status" className="flex animate-rise items-center justify-center gap-2 border-b border-line bg-raised px-4 py-2.5 text-sm">
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />Waking up free backend server (~30–60s)...
        </div>
      )}
      {(state === 'offline' || state === 'degraded') && (
        <div role="alert" className="flex flex-wrap items-center justify-center gap-3 border-b border-line bg-false/10 px-4 py-2 text-sm">
          {state === 'offline' ? 'The server is not responding.' : 'The server cannot reach its database.'}
          <button className="btn btn-quiet min-h-8 px-3" onClick={retry}>Try again</button>
        </div>
      )}
      {historyOpen && <HistorySidebar activeId={videoId} onClose={() => setHistoryOpen(false)} onOpen={(id) => { setHistoryOpen(false); go(`/app?video=${id}`) }} />}

      <div className="flex items-start">
        <main className="min-w-0 flex-1 px-4 pb-24 pt-6 sm:px-6 sm:pt-8">
          <ErrorBoundary area="This view" resetKey={videoId}>
            {!videoId ? <AnalyzePanel health={health} onAccepted={accepted} />
              : error ? (
                <div role="alert" className="panel mx-auto max-w-2xl p-6">
                  <h1 className="text-xl font-bold">This check could not be opened</h1>
                  <p className="mt-2 text-muted">{error}</p>
                  <div className="mt-5 flex gap-2">
                    <button className="btn btn-primary" onClick={() => setReload((n) => n + 1)}>Try again</button>
                    <button className="btn btn-quiet" onClick={() => go('/app')}>Check another video</button>
                  </div>
                </div>
              ) : result ? (
                <ResultsView
                  key={videoId} result={result} localUrl={localVideos.get(videoId) ?? null} seekRef={seekRef}
                  onAttach={(file) => { remember(videoId, file); setAttached((n) => n + 1) }}
                  onClaimChange={updateClaim} onDeleted={() => go('/app')}
                />
              ) : status?.status === 'failed' ? (
                <div role="alert" className="panel mx-auto max-w-2xl p-6">
                  <h1 className="text-xl font-bold">The check stopped</h1>
                  <p className="mt-2 text-muted">{status.error_message}</p>
                  <button className="btn btn-primary mt-5" onClick={() => go('/app')}>Start a new check</button>
                </div>
              ) : status ? <ProgressStepper status={status} /> : <ResultSkeleton />}
          </ErrorBoundary>
        </main>
        {chatReady && chatOpen && (
          <ErrorBoundary area="Chat" resetKey={videoId}>
            <ChatDrawer key={videoId ?? 'general'} videoId={videoId} onSeek={seek} onClose={() => setChatOpen(false)} />
          </ErrorBoundary>
        )}
      </div>
      {chatReady && !chatOpen && (
        <button onClick={() => setChatOpen(true)} aria-label="Ask a question" className={`btn btn-primary fixed bottom-4 right-4 z-20 min-h-12 rounded-full px-5 shadow-xl ${videoId ? 'max-sm:size-14 max-sm:px-0' : 'max-md:static max-md:mx-auto max-md:-mt-18 max-md:mb-6 max-md:flex'}`}>
          <MessagesSquare className="size-5" aria-hidden="true" /><span className={videoId ? 'max-sm:sr-only' : ''}>Ask a question</span>
        </button>
      )}
    </div>
  )
}
