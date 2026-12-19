import { X } from 'lucide-react'
import { useEffect, useState, type CSSProperties } from 'react'
import { api, errorText } from '../api/client'
import type { Video } from '../api/types'
import { formatDate, languageName } from '../lib/format'
import { VERDICTS } from '../lib/verdicts'

interface Props { activeId: string | null; onOpen: (id: string) => void; onClose: () => void }

export function HistorySidebar({ activeId, onOpen, onClose }: Props) {
  const [videos, setVideos] = useState<Video[]>([])
  const [total, setTotal] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    api.videos(page).then((list) => {
      if (cancelled) return
      setVideos((known) => [...known.filter((v) => !list.items.some((n) => n.id === v.id)), ...list.items])
      setTotal(list.total)
    }).catch((e) => !cancelled && setError(errorText(e)))
    return () => { cancelled = true }
  }, [page])

  useEffect(() => {
    const close = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [onClose])

  return (
    <>
      <div className="fixed inset-0 z-30 bg-black/50" onClick={onClose} />
      <aside
        aria-label="History" style={{ '--slide-from': '-24px' } as CSSProperties}
        className="fixed inset-y-0 left-0 z-40 flex w-80 max-w-[88vw] animate-slide flex-col border-r border-line bg-surface"
      >
        <div className="flex h-14 items-center justify-between border-b border-line pl-4 pr-2">
          <h2 className="font-bold">History</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close history" autoFocus><X className="size-5" /></button>
        </div>
        <div className="flex-1 space-y-1 overflow-y-auto overscroll-contain p-2">
          {error && <p role="alert" className="p-2 text-sm text-false">{error}</p>}
          {total === null && !error && Array.from({ length: 5 }, (_, i) => <div key={i} className="skeleton h-16" />)}
          {total === 0 && <p className="p-2 text-sm text-muted">Videos you check will be listed here.</p>}
          {videos.map((video) => {
            const verdict = video.overall_verdict && VERDICTS[video.overall_verdict]
            const Icon = verdict?.icon
            return (
              <button
                key={video.id} onClick={() => onOpen(video.id)} aria-current={video.id === activeId}
                className={`block w-full rounded-lg p-3 text-left transition hover:bg-raised ${video.id === activeId ? 'bg-raised' : ''}`}
              >
                <span className="block truncate text-sm font-semibold">{video.title}</span>
                <span className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted">
                  {verdict && Icon
                    ? <span className={`flex items-center gap-1 ${verdict.text}`}><Icon className="size-3.5" aria-hidden="true" />{verdict.label}</span>
                    : <span>{video.status === 'failed' ? 'Failed' : 'In progress'}</span>}
                  {video.detected_language && <span>{languageName(video.detected_language)}</span>}
                  <span>{formatDate(video.created_at)}</span>
                </span>
              </button>
            )
          })}
          {total !== null && videos.length < total && (
            <button className="btn btn-quiet w-full" onClick={() => setPage((p) => p + 1)}>Show older</button>
          )}
        </div>
      </aside>
    </>
  )
}
