export type Verdict = 'TRUE-CURRENT' | 'TRUE-HISTORICAL' | 'FALSE' | 'MISLEADING/OUTDATED' | 'UNVERIFIED'
export type Stance = 'SUPPORTS' | 'CONTRADICTS' | 'NEUTRAL' | 'UNRELATED'
export type Status =
  | 'queued' | 'extracting' | 'translating' | 'retrieving' | 'verifying' | 'completed' | 'failed'

export interface Health {
  status: 'ok' | 'degraded'
  db_ok: boolean
  db_dialect: string
  extraction_mode: 'cloud_light' | 'worker_queue'
  gemini_configured: boolean
  search_connectors: Record<string, boolean>
  max_upload_mb: number
  max_video_seconds: number
}

export interface Video {
  id: string
  title: string
  source_type: 'upload' | 'url'
  source_url: string | null
  duration_sec: number | null
  detected_language: string | null
  language_confidence: number | null
  event_id: string | null
  upload_date: string | null
  status: Status
  progress_pct: number
  current_stage: string | null
  error_message: string | null
  overall_verdict: Verdict | null
  overall_summary: string | null
  created_at: string
}

export interface VideoStatus {
  video_id: string
  status: Status
  progress_pct: number
  current_stage: string | null
  error_message: string | null
}

export interface Shot {
  id: string
  shot_index: number
  start_sec: number
  end_sec: number
}

export interface Evidence {
  id: string
  url: string
  domain: string
  title: string | null
  source_type: string
  published_date: string | null
  trust_score: number
  chunk_text: string
  language: string | null
  stance: Stance
  relevance_score: number
}

export interface Claim {
  id: string
  start_sec: number
  end_sec: number
  modality_source: 'ASR' | 'OCR' | 'VISUAL' | 'COMBINED'
  claim_text_original: string
  claim_text_english: string
  human_corrected_text: string | null
  source_lang: string | null
  event_date_extracted: string | null
  verdict: Verdict
  confidence: number
  explanation: string | null
  keyframe_url: string | null
  evidence: Evidence[]
}

export interface Result {
  video: Video
  shots: Shot[]
  claims: Claim[]
}

export interface Citation {
  kind: 'source' | 'timestamp'
  label: string
  url?: string | null
  title?: string | null
  domain?: string | null
  published_date?: string | null
  start_sec?: number | null
  end_sec?: number | null
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  citations: Citation[]
  abstained: boolean
}
