import { CircleCheck, CircleX, History, ShieldQuestionMark, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { Stance, Verdict } from '../api/types'

interface VerdictStyle {
  label: string
  meaning: string
  icon: LucideIcon
  text: string
  fill: string
  badge: string
}

export const VERDICTS: Record<Verdict, VerdictStyle> = {
  FALSE: {
    label: 'False', meaning: 'Reliable sources contradict this.', icon: CircleX,
    text: 'text-false', fill: 'bg-false', badge: 'text-false bg-false/12 border-false/40',
  },
  'MISLEADING/OUTDATED': {
    label: 'Misleading or outdated', meaning: 'Real facts, but old or missing context.', icon: TriangleAlert,
    text: 'text-outdated', fill: 'bg-outdated', badge: 'text-outdated bg-outdated/12 border-outdated/40',
  },
  'TRUE-CURRENT': {
    label: 'True, current', meaning: 'Supported by sources and still current.', icon: CircleCheck,
    text: 'text-current-v', fill: 'bg-current-v', badge: 'text-current-v bg-current-v/12 border-current-v/40',
  },
  'TRUE-HISTORICAL': {
    label: 'True, historical', meaning: 'Accurate, and shown as a past event.', icon: History,
    text: 'text-historical', fill: 'bg-historical', badge: 'text-historical bg-historical/12 border-historical/40',
  },
  UNVERIFIED: {
    label: 'Unverified', meaning: 'Not enough evidence to decide.', icon: ShieldQuestionMark,
    text: 'text-unverified', fill: 'bg-unverified', badge: 'text-unverified bg-unverified/12 border-unverified/40',
  },
}

export const STANCES: Record<Stance, { label: string; className: string }> = {
  SUPPORTS: { label: 'Supports', className: 'text-current-v border-current-v/40' },
  CONTRADICTS: { label: 'Contradicts', className: 'text-false border-false/40' },
  NEUTRAL: { label: 'Neutral', className: 'text-muted border-line' },
  UNRELATED: { label: 'Not related', className: 'text-muted border-line' },
}

export type Filter = 'all' | 'false' | 'outdated' | 'true' | 'unverified'

export const FILTERS: { id: Filter; label: string; matches: (v: Verdict) => boolean }[] = [
  { id: 'all', label: 'All', matches: () => true },
  { id: 'false', label: 'False', matches: (v) => v === 'FALSE' },
  { id: 'outdated', label: 'Outdated', matches: (v) => v === 'MISLEADING/OUTDATED' },
  { id: 'true', label: 'True', matches: (v) => v.startsWith('TRUE') },
  { id: 'unverified', label: 'Unverified', matches: (v) => v === 'UNVERIFIED' },
]
