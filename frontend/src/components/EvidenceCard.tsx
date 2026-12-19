import { ExternalLink } from 'lucide-react'
import type { Evidence } from '../api/types'
import { formatDate, languageName } from '../lib/format'
import { STANCES } from '../lib/verdicts'

const SOURCE_NAMES: Record<string, string> = {
  ddg: 'Web search', tavily: 'Tavily', gnews: 'GNews', reddit: 'Reddit', bluesky: 'Bluesky',
}

export function EvidenceCard({ evidence }: { evidence: Evidence }) {
  const stance = STANCES[evidence.stance]
  return (
    <article className="rounded-lg border border-line bg-bg p-3 text-sm">
      <div className="flex items-start justify-between gap-3">
        <a href={evidence.url} target="_blank" rel="noopener noreferrer nofollow" className="min-w-0 font-semibold underline-offset-2 [overflow-wrap:anywhere] hover:underline">
          {evidence.title || evidence.domain}
          <ExternalLink className="ml-1 inline size-3.5 text-muted" aria-label="(opens in a new tab)" />
        </a>
        <span className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-semibold ${stance.className}`}>{stance.label}</span>
      </div>
      <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted">
        <span>{evidence.domain}</span>
        <span>{formatDate(evidence.published_date)}</span>
        <span>{SOURCE_NAMES[evidence.source_type] ?? evidence.source_type}</span>
        {evidence.language && <span>{languageName(evidence.language)}</span>}
      </p>
      <p className="mt-2 line-clamp-4 text-muted [overflow-wrap:anywhere]" dir="auto">{evidence.chunk_text}</p>
    </article>
  )
}
