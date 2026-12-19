import { Play } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Citation } from '../api/types'

interface Props { content: string; citations: Citation[]; onSeek: (seconds: number) => void }

const TOKEN = /(\*\*[^*\n]+\*\*|\[S\d+\]|\[\d{2,}:\d{2}-\d{2,}:\d{2}\])/g

/** Renders the small Markdown subset the chatbot uses. Text is never inserted as HTML. */
export function MessageBody({ content, citations, onSeek }: Props) {
  const byLabel = new Map(citations.map((c) => [c.label, c]))

  function inline(text: string): ReactNode[] {
    return text.split(TOKEN).map((part, i) => {
      if (part.startsWith('**') && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>
      const citation = part.startsWith('[') ? byLabel.get(part.slice(1, -1)) : undefined
      if (citation?.kind === 'timestamp') {
        return (
          <button key={i} onClick={() => onSeek(citation.start_sec ?? 0)} aria-label={`Play from ${citation.label}`} className="mx-0.5 inline-flex items-center gap-1 rounded bg-raised px-1.5 py-0.5 text-xs font-semibold tabular-nums pointer-coarse:my-0.5 pointer-coarse:min-h-8 pointer-coarse:px-2.5 transition hover:bg-ink hover:text-bg">
            <Play className="size-3" aria-hidden="true" />{citation.label}
          </button>
        )
      }
      if (citation?.kind === 'source' && citation.url) {
        return (
          <a key={i} href={citation.url} target="_blank" rel="noopener noreferrer nofollow" title={citation.title ?? undefined} className="mx-0.5 inline-block rounded border border-historical/50 px-1.5 pointer-coarse:my-0.5 pointer-coarse:px-2.5 pointer-coarse:py-1.5 text-xs font-semibold text-historical transition hover:bg-historical/15">
            {citation.label} {citation.domain}
          </a>
        )
      }
      return part
    })
  }

  const blocks: ReactNode[] = []
  let items: string[] = []
  const flush = () => {
    if (!items.length) return
    const list = items
    items = []
    blocks.push(<ul key={blocks.length} className="list-disc space-y-1 pl-5">{list.map((item, i) => <li key={i}>{inline(item)}</li>)}</ul>)
  }
  for (const line of content.split('\n')) {
    const bullet = line.match(/^\s*[-*•]\s+(.*)/)
    if (bullet) items.push(bullet[1])
    else {
      flush()
      if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line.replace(/^#+\s*/, ''))}</p>)
    }
  }
  flush()
  return <div dir="auto" className="space-y-2 text-sm leading-relaxed [overflow-wrap:anywhere]">{blocks}</div>
}
