import { Check } from 'lucide-react'
import type { VideoStatus } from '../api/types'

const STEPS = [
  ['queued', 'Queued'], ['extracting', 'Extracting'], ['translating', 'Translating to EN'],
  ['retrieving', 'Dual-Query RAG'], ['verifying', 'Verifying'],
] as const

export function ProgressStepper({ status }: { status: VideoStatus | null }) {
  const current = Math.max(0, STEPS.findIndex(([id]) => id === status?.status))
  const progress = status?.progress_pct ?? 0
  return (
    <section className="mx-auto w-full max-w-2xl animate-rise" aria-labelledby="progress-title">
      <h1 id="progress-title" className="text-3xl font-extrabold tracking-tight">Checking your video</h1>
      <p className="mt-2 text-muted" aria-live="polite">{status?.current_stage ?? 'Connecting to the job'}</p>
      <div role="progressbar" aria-label="Analysis progress" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} className="mt-6 h-2 overflow-hidden rounded-full bg-raised">
        <div className="h-full rounded-full bg-historical transition-[width] duration-700" style={{ width: `${Math.max(progress, 3)}%` }} />
      </div>
      <ol className="mt-6 space-y-1">
        {STEPS.map(([id, label], index) => (
          <li key={id} aria-current={index === current ? 'step' : undefined} className={`flex items-center gap-3 rounded-lg px-3 py-2.5 transition-colors ${index === current ? 'bg-surface font-semibold' : 'text-muted'}`}>
            <span className="flex size-6 items-center justify-center">
              {index < current
                ? <Check className="size-5 text-current-v" aria-label="Done" />
                : index === current ? (
                  <span className="relative flex size-3">
                    <span className="absolute inset-0 animate-ping rounded-full bg-historical" />
                    <span className="relative size-3 rounded-full bg-historical" />
                  </span>
                ) : <span className="size-2.5 rounded-full bg-line" />}
            </span>
            {label}
          </li>
        ))}
      </ol>
      <p className="mt-6 text-sm text-muted">You can leave this page. The result will be in your history.</p>
    </section>
  )
}
