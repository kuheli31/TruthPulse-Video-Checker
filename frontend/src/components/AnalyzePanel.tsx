import { FileVideo, Link2, LoaderCircle, Upload, X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { api, errorText } from '../api/client'
import type { Health } from '../api/types'
import { LanguageSelect } from './LanguageSelect'

const EXTENSIONS = ['mp4', 'm4v', 'mov', 'webm', '3gp']

function readDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const video = document.createElement('video')
    const url = URL.createObjectURL(file)
    const finish = (value: number | null) => { clearTimeout(timer); URL.revokeObjectURL(url); resolve(value) }
    const timer = setTimeout(() => finish(null), 4000)
    video.preload = 'metadata'
    video.onloadedmetadata = () => finish(Number.isFinite(video.duration) ? video.duration : null)
    video.onerror = () => finish(null)
    video.src = url
  })
}

interface Props { health: Health | null; onAccepted: (id: string, file: File | null) => void }

export function AnalyzePanel({ health, onAccepted }: Props) {
  const maxMb = health?.max_upload_mb ?? 25
  const maxSeconds = health?.max_video_seconds ?? 120
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [url, setUrl] = useState('')
  const [language, setLanguage] = useState('auto')
  const [uploadDate, setUploadDate] = useState('')
  const [eventId, setEventId] = useState('')
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const ids = useId()

  useEffect(() => {
    if (!file) return setPreview('')
    const objectUrl = URL.createObjectURL(file)
    setPreview(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [file])

  async function pick(chosen: File | undefined) {
    if (!chosen) return
    setError('')
    const extension = chosen.name.split('.').pop()?.toLowerCase() ?? ''
    if (!EXTENSIONS.includes(extension)) return setError('Use an MP4, MOV, WebM, M4V or 3GP video.')
    if (chosen.size > maxMb * 1024 * 1024) return setError(`This file is larger than ${maxMb} MB. Trim or compress it first.`)
    const duration = await readDuration(chosen)
    if (duration && duration > maxSeconds + 1) return setError(`This video is ${Math.round(duration)} seconds long. The limit is ${maxSeconds} seconds.`)
    setFile(chosen)
    setUrl('')
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    void pick(event.dataTransfer.files[0])
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file && !url.trim()) return setError('Add a video file or paste a link first.')
    setBusy(true)
    setError('')
    const options = { language, uploadDate, eventId: eventId.trim() }
    try {
      const job = file ? await api.analyzeFile(file, options) : await api.analyzeUrl(url.trim(), options)
      onAccepted(job.video_id, file)
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto w-full max-w-2xl animate-rise">
      <h1 className="text-balance text-3xl font-extrabold tracking-tight">Check a video</h1>
      <p className="mt-2 text-muted">Each claim is matched to dated sources and to the moment it appears.</p>
      {health && !health.gemini_configured && (
        <p role="alert" className="mt-5 rounded-lg border border-outdated/50 bg-outdated/10 p-3 text-sm">
          The server has no Gemini API key yet, so it cannot analyse videos. Add <code>GEMINI_API_KEY</code> to the backend settings and restart it.
        </p>
      )}

      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setDragging(false)}
        onDrop={drop}
        className={`mt-6 rounded-xl border-2 border-dashed transition duration-200 ${dragging ? 'scale-[1.010] border-historical bg-historical/10 shadow-[0_0_40px_-8px_var(--historical)]' : 'border-line bg-surface'}`}
      >
        <input ref={input} type="file" hidden accept={EXTENSIONS.map((e) => `.${e}`).join(',')} onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
        {file ? (
          <div className="flex items-center gap-4 p-4">
            <video src={preview} muted className="h-28 w-20 rounded-lg bg-black object-cover" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold">{file.name}</p>
              <p className="text-sm text-muted">{(file.size / 1024 / 1024).toFixed(1)} MB</p>
            </div>
            <button type="button" className="icon-btn" onClick={() => setFile(null)} aria-label="Remove file"><X className="size-5" /></button>
          </div>
        ) : (
          <button type="button" onClick={() => input.current?.click()} className="flex w-full flex-col items-center rounded-xl px-4 py-12">
            {dragging ? <FileVideo className="size-9 text-historical" aria-hidden="true" /> : <Upload className="size-9 text-muted" aria-hidden="true" />}
            <span className="mt-3 text-lg font-semibold">{dragging ? 'Drop to add this video' : 'Drop a video here or browse'}</span>
            <span className="mt-1 text-sm text-muted">MP4, MOV, WebM, M4V or 3GP, up to {maxMb} MB and {maxSeconds} seconds</span>
          </button>
        )}
      </div>

      {!file && (
        <div className="mt-5">
          <label htmlFor={`${ids}-url`} className="text-sm font-semibold">Or paste a link</label>
          <div className="relative mt-1.5">
            <Link2 className="pointer-events-none absolute left-3 top-3 size-5 text-muted" aria-hidden="true" />
            <input id={`${ids}-url`} type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.youtube.com/shorts/…" className="field pl-10" />
          </div>
          <p className="mt-1.5 text-sm text-muted">YouTube or a direct video file. For TikTok and Instagram, save the clip and upload it.</p>
        </div>
      )}

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="language" className="mb-1.5 block text-sm font-semibold">Spoken language</label>
          <LanguageSelect value={language} onChange={setLanguage} />
        </div>
        <div>
          <label htmlFor={`${ids}-date`} className="mb-1.5 block text-sm font-semibold">Date posted <span className="font-normal text-muted">(optional)</span></label>
          <input id={`${ids}-date`} type="date" value={uploadDate} max={new Date().toLocaleDateString('en-CA')} onChange={(e) => setUploadDate(e.target.value)} className="field" />
        </div>
      </div>
      <details className="mt-4 text-sm">
        <summary className="w-fit rounded font-semibold text-muted hover:text-ink">Research options</summary>
        <label htmlFor={`${ids}-event`} className="mt-3 block font-semibold">Event ID</label>
        <input id={`${ids}-event`} value={eventId} maxLength={120} onChange={(e) => setEventId(e.target.value)} placeholder="delhi-flood-2023" className="field mt-1.5" />
        <p className="mt-1.5 text-muted">Give videos about the same event one ID, so a train/test split can keep them together.</p>
      </details>

      {error && <p role="alert" className="mt-5 rounded-lg border border-false/40 bg-false/10 p-3 text-sm">{error}</p>}
      <button type="submit" disabled={busy} className="btn btn-primary mt-6 min-h-12 w-full text-base">
        {busy && <LoaderCircle className="size-5 animate-spin" aria-hidden="true" />}
        {busy ? (file ? 'Uploading video' : 'Starting check') : 'Check this video'}
      </button>
    </form>
  )
}
