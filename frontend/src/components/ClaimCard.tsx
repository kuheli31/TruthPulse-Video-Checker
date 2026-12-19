import { CalendarDays, ChevronDown, LoaderCircle, Pencil, Play } from 'lucide-react'
import { useId, useState } from 'react'
import { api, errorText } from '../api/client'
import type { Claim } from '../api/types'
import { formatDate, languageName, span } from '../lib/format'
import { VERDICTS } from '../lib/verdicts'
import { EvidenceCard } from './EvidenceCard'
import { useToast } from './Toasts'

const MODALITY = {
  ASR: 'Spoken words', OCR: 'On-screen text', VISUAL: 'Shown in the picture', COMBINED: 'Spoken and on screen',
}

interface Props { claim: Claim; active: boolean; onSeek: (claim: Claim) => void; onChange: (claim: Claim) => void }

export function ClaimCard({ claim, active, onSeek, onChange }: Props) {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const id = useId()
  const verdict = VERDICTS[claim.verdict]
  const Icon = verdict.icon
  const confidence = Math.round(claim.confidence * 100)
  const translated = claim.claim_text_english !== claim.claim_text_original

  async function save() {
    setSaving(true)
    try {
      onChange(await api.correctClaim(claim.id, draft.trim()))
      setEditing(false)
      toast(draft.trim() ? 'Correction saved' : 'Correction removed')
    } catch (error) {
      toast(errorText(error), 'error')
    } finally {
      setSaving(false)
    }
  }

  return (
    <article id={`claim-${claim.id}`} className={`panel scroll-mt-20 p-4 transition duration-200 hover:-translate-y-0.5 hover:shadow-lg sm:p-5 ${active ? 'border-ink' : ''}`}>
      <div className="flex flex-wrap items-center gap-2">
        <button onClick={() => onSeek(claim)} className="inline-flex min-h-8 pointer-coarse:min-h-11 items-center gap-1.5 rounded-md bg-raised px-2.5 text-sm font-semibold tabular-nums transition hover:bg-ink hover:text-bg" aria-label={`Play from ${span(claim.start_sec, claim.end_sec)}`}>
          <Play className="size-3.5" aria-hidden="true" />[{span(claim.start_sec, claim.end_sec)}]
        </button>
        <span className={`inline-flex min-h-8 items-center gap-1.5 rounded-md border px-2.5 text-sm font-bold ${verdict.badge}`} title={verdict.meaning}>
          <Icon className="size-4" aria-hidden="true" />{verdict.label}
        </span>
        <span className="rounded border border-line px-1.5 py-0.5 text-xs font-semibold text-muted" title={MODALITY[claim.modality_source]}>{claim.modality_source}</span>
      </div>

      <div className="mt-3 flex gap-4">
        <div className="min-w-0 flex-1">
          <p dir="auto" lang={claim.source_lang ?? undefined} className="text-lg font-semibold leading-snug [overflow-wrap:anywhere]">{claim.claim_text_original}</p>
          {translated && (
            <details className="mt-2 text-sm">
              <summary className="w-fit rounded text-muted hover:text-ink">{claim.source_lang === 'en' ? 'Checked as' : `English translation from ${languageName(claim.source_lang)}`}</summary>
              <p className="mt-1">{claim.claim_text_english}</p>
            </details>
          )}
        </div>
        {claim.keyframe_url && <img src={claim.keyframe_url} alt="Frame from this moment" loading="lazy" className="h-24 rounded-lg object-cover" />}
      </div>

      {claim.explanation && <p className="mt-3 max-w-prose text-sm leading-relaxed">{claim.explanation}</p>}

      <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-muted">
        <div className="flex items-center gap-2">
          <span id={`${id}-confidence`}>Confidence</span>
          <div role="meter" aria-labelledby={`${id}-confidence`} aria-valuenow={confidence} aria-valuemin={0} aria-valuemax={100} className="h-1.5 w-24 overflow-hidden rounded-full bg-raised">
            <div className={`h-full origin-left animate-[grow_0.700s_ease-out_both] rounded-full ${verdict.fill}`} style={{ width: `${confidence}%` }} />
          </div>
          <span className="tabular-nums text-ink">{confidence}%</span>
        </div>
        {claim.event_date_extracted && (
          <span className="flex items-center gap-1.5"><CalendarDays className="size-4" aria-hidden="true" />Event dated {formatDate(claim.event_date_extracted)}</span>
        )}
      </div>

      {editing ? (
        <div className="mt-4">
          <label htmlFor={`${id}-correction`} className="text-sm font-semibold">Corrected transcript</label>
          <textarea id={`${id}-correction`} dir="auto" autoFocus rows={3} maxLength={5000} value={draft} onChange={(e) => setDraft(e.target.value)} className="field mt-1.5 py-2" />
          <div className="mt-2 flex gap-2">
            <button className="btn btn-primary" onClick={save} disabled={saving}>{saving && <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />}Save correction</button>
            <button className="btn btn-quiet" onClick={() => setEditing(false)} disabled={saving}>Cancel</button>
          </div>
        </div>
      ) : claim.human_corrected_text && (
        <p className="mt-4 rounded-lg bg-raised p-3 text-sm"><span className="font-semibold">Corrected: </span><span dir="auto">{claim.human_corrected_text}</span></p>
      )}

      <div className="mt-4 flex flex-wrap gap-1 border-t border-line pt-2 text-sm font-semibold">
        {claim.evidence.length > 0 ? (
          <button onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg px-2 hover:bg-raised">
            <ChevronDown className={`size-4 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
            {claim.evidence.length} {claim.evidence.length === 1 ? 'source' : 'sources'}
          </button>
        ) : <span className="inline-flex min-h-10 items-center px-2 font-normal text-muted">No sources found</span>}
        {!editing && (
          <button onClick={() => { setDraft(claim.human_corrected_text ?? claim.claim_text_original); setEditing(true) }} className="inline-flex min-h-10 items-center gap-1.5 rounded-lg px-2 text-muted hover:bg-raised hover:text-ink">
            <Pencil className="size-4" aria-hidden="true" />Correct transcript
          </button>
        )}
      </div>
      {open && <div className="mt-2 animate-rise space-y-2">{claim.evidence.map((e) => <EvidenceCard key={e.id} evidence={e} />)}</div>}
    </article>
  )
}
