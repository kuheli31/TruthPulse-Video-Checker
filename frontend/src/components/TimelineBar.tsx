import type { Claim } from '../api/types'
import { mmss, span } from '../lib/format'
import { VERDICTS } from '../lib/verdicts'

interface Props { claims: Claim[]; duration: number; time: number; activeId: string | null; onSelect: (claim: Claim) => void }

/** Give overlapping claims their own row so every marker stays clickable. */
function assignLanes(claims: Claim[]): Map<string, number> {
  const ends: number[] = []
  const lanes = new Map<string, number>()
  for (const claim of [...claims].sort((a, b) => a.start_sec - b.start_sec)) {
    let lane = ends.findIndex((end) => end <= claim.start_sec)
    if (lane === -1) lane = ends.length
    ends[lane] = Math.max(claim.end_sec, claim.start_sec + 0.5)
    lanes.set(claim.id, lane)
  }
  return lanes
}

export function TimelineBar({ claims, duration, time, activeId, onSelect }: Props) {
  const lanes = assignLanes(claims)
  const rows = Math.max(1, ...[...lanes.values()].map((lane) => lane + 1))
  const percent = (seconds: number) => Math.min(100, (seconds / duration) * 100)
  return (
    <div>
      <div className="relative rounded-md bg-raised [--row:28px] pointer-coarse:[--row:44px]" style={{ height: `calc(var(--row) * ${rows} + 4px)` }} role="group" aria-label="Claims on the video timeline">
        {claims.map((claim) => {
          const style = VERDICTS[claim.verdict]
          const left = percent(claim.start_sec)
          const label = `${span(claim.start_sec, claim.end_sec)}, ${style.label}`
          return (
            <button
              key={claim.id} onClick={() => onSelect(claim)} aria-label={`${label}: ${claim.claim_text_english}`}
              className={`group absolute h-[calc(var(--row)-4px)] min-w-2.5 rounded transition duration-150 hover:z-10 hover:brightness-110 ${style.fill} ${activeId === claim.id ? 'z-10 ring-2 ring-ink' : ''}`}
              style={{ left: `${left}%`, width: `calc(${percent(claim.end_sec) - left}% - 2px)`, top: `calc(var(--row) * ${lanes.get(claim.id) ?? 0} + 4px)` }}
            >
              <span className={`panel pointer-events-none absolute bottom-full z-20 mb-2 hidden w-56 px-3 py-2 text-left text-xs shadow-xl group-hover:block group-focus-visible:block ${left > 50 ? 'right-0' : 'left-0'}`}>
                <span className={`font-semibold ${style.text}`}>{label}</span>
                <span className="mt-1 line-clamp-3 block text-ink">{claim.claim_text_english}</span>
              </span>
            </button>
          )
        })}
        <div className="pointer-events-none absolute inset-y-0 z-10 w-0.5 bg-ink transition-[left] duration-200 ease-linear" style={{ left: `${percent(time)}%` }} />
      </div>
      <div className="mt-1.5 flex justify-between text-xs tabular-nums text-muted"><span>{mmss(time)}</span><span>{mmss(duration)}</span></div>
    </div>
  )
}
