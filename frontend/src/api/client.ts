import type { ChatMessage, Claim, Health, Result, Status, Video, VideoStatus } from './types'

const BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(BASE + path, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('The server cannot be reached. Check your connection and try again.', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    const message =
      typeof detail === 'string' ? detail
      : Array.isArray(detail) && detail[0]?.msg ? String(detail[0].msg)
      : `The server answered with an error (${response.status}).`
    throw new ApiError(message, response.status)
  }
  return response
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json()
}

const body = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

export interface AnalyzeOptions {
  language: string
  eventId: string
  uploadDate: string
}

type Accepted = { video_id: string; status: Status }

export const api = {
  health: (signal?: AbortSignal) => json<Health>('/api/health', { signal }),
  videos: (page = 1) => json<{ items: Video[]; total: number }>(`/api/videos?page=${page}&page_size=20`),
  status: (id: string) => json<VideoStatus>(`/api/videos/${id}/status`),
  result: (id: string) => json<Result>(`/api/videos/${id}/result`),
  remove: (id: string) => request(`/api/videos/${id}`, { method: 'DELETE' }),
  analyzeUrl: (url: string, o: AnalyzeOptions) =>
    json<Accepted>('/api/videos/analyze', body('POST', {
      url, language_hint: o.language, event_id: o.eventId || null, upload_date: o.uploadDate || null,
    })),
  analyzeFile: (file: File, o: AnalyzeOptions) => {
    const form = new FormData()
    form.append('file', file)
    form.append('language_hint', o.language)
    if (o.eventId) form.append('event_id', o.eventId)
    if (o.uploadDate) form.append('upload_date', o.uploadDate)
    return json<Accepted>('/api/videos/analyze', { method: 'POST', body: form })
  },
  correctClaim: (id: string, text: string) =>
    json<Claim>(`/api/claims/${id}`, body('PATCH', { human_corrected_text: text || null })),
  ask: (question: string, sessionId: string | null, videoId: string | null) =>
    json<{ session_id: string; message: ChatMessage }>('/api/chat', body('POST', {
      question, session_id: sessionId, video_id: videoId,
    })),
  chat: (sessionId: string) =>
    json<{ session_id: string; messages: ChatMessage[] }>(`/api/chat/${sessionId}`),
  async download(id: string, format: 'json' | 'csv') {
    const blob = await (await request(`/api/export/${id}?format=${format}`)).blob()
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = `truthpulse-${id}.${format}`
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
  },
}

export const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'Something went wrong. Please try again.'
