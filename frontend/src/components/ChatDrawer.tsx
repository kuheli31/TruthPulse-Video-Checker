import { Check, Copy, MessagesSquare, PanelRightClose, SendHorizontal, ShieldQuestionMark } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, errorText } from '../api/client'
import type { ChatMessage } from '../api/types'
import { MessageBody } from './MessageBody'
import { useToast } from './Toasts'

const VIDEO_PROMPTS = ['Which timestamp is misleading?', 'Why was this marked outdated?', 'Show contradicting sources']
const GENERAL_PROMPTS = ['Is the Great Wall of China visible from space?', 'Did the WHO declare the end of the COVID-19 emergency?']

interface Props { videoId: string | null; onSeek: (seconds: number) => void; onClose: () => void }

/** Mount with key={videoId} so each video keeps its own conversation. */
export function ChatDrawer({ videoId, onSeek, onClose }: Props) {
  const storageKey = `chat:${videoId ?? 'general'}`
  const toast = useToast()
  const [sessionId, setSessionId] = useState(() => sessionStorage.getItem(storageKey))
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [loading, setLoading] = useState(sessionId !== null)
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const prompts = videoId ? VIDEO_PROMPTS : GENERAL_PROMPTS

  useEffect(() => {
    const saved = sessionStorage.getItem(storageKey)
    if (!saved) return
    let cancelled = false
    api.chat(saved)
      .then((chat) => !cancelled && setMessages(chat.messages))
      .catch(() => {
        if (cancelled) return
        sessionStorage.removeItem(storageKey)
        setSessionId(null)
      })
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [storageKey])

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight, behavior: 'smooth' })
  }, [messages, busy])

  async function ask(text: string) {
    const trimmed = text.trim()
    if (!trimmed || busy) return
    const pending: ChatMessage = { id: `local-${Date.now()}`, role: 'user', content: trimmed, citations: [], abstained: false }
    setMessages((all) => [...all, pending])
    setQuestion('')
    setBusy(true)
    try {
      const reply = await api.ask(trimmed, sessionId, videoId)
      sessionStorage.setItem(storageKey, reply.session_id)
      setSessionId(reply.session_id)
      setMessages((all) => [...all, reply.message])
    } catch (error) {
      // Give the question back so nothing has to be retyped.
      setMessages((all) => all.filter((m) => m.id !== pending.id))
      setQuestion(trimmed)
      toast(errorText(error), 'error')
    } finally {
      setBusy(false)
    }
  }

  async function copy(message: ChatMessage) {
    const sources = message.citations.filter((c) => c.url).map((c) => `[${c.label}] ${c.url}`)
    try {
      await navigator.clipboard.writeText([message.content, ...sources].join('\n'))
      setCopied(message.id)
      setTimeout(() => setCopied(''), 1500)
    } catch {
      toast('The browser blocked copying.', 'error')
    }
  }

  return (
    <aside aria-label="Evidence chat" className="fixed inset-y-0 right-0 z-40 flex w-full animate-slide flex-col border-l border-line bg-surface sm:w-96 xl:sticky xl:top-14 xl:z-10 xl:h-[calc(100dvh-3.5rem)] xl:shrink-0">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-line pl-4 pr-2">
        <h2 className="font-bold">{videoId ? 'Ask about this video' : 'Ask about a claim'}</h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close chat"><PanelRightClose className="size-5" /></button>
      </div>

      <div ref={log} role="log" aria-live="polite" className="flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
        {loading && <><div className="skeleton ml-auto h-10 w-2/3" /><div className="skeleton h-24" /></>}
        {!loading && !messages.length && !busy && (
          <div>
            <MessagesSquare className="size-7 text-muted" aria-hidden="true" />
            <p className="mt-3 text-sm text-muted">
              {videoId ? 'Answers use only this video and its collected sources.' : 'Each question is searched on the web, and answers cite what was found.'} Ask in any language.
            </p>
            <div className="mt-4 flex flex-col items-start gap-2">
              {prompts.map((p) => <button key={p} onClick={() => void ask(p)} className="rounded-lg border border-line px-3 py-2 text-left text-sm transition hover:bg-raised">{p}</button>)}
            </div>
          </div>
        )}
        {messages.map((m) => m.role === 'user' ? (
          <p key={m.id} dir="auto" className="ml-auto w-fit max-w-[85%] animate-rise whitespace-pre-wrap rounded-2xl rounded-br-sm bg-raised px-3.5 py-2 text-sm [overflow-wrap:anywhere]">{m.content}</p>
        ) : (
          <div key={m.id} className="animate-rise">
            {m.abstained && (
              <p className="mb-2 inline-flex items-center gap-1.5 rounded-md border border-unverified/40 bg-unverified/12 px-2 py-1 text-xs font-semibold text-unverified">
                <ShieldQuestionMark className="size-3.5" aria-hidden="true" />Not enough evidence
              </p>
            )}
            <MessageBody content={m.content} citations={m.citations} onSeek={onSeek} />
            <button onClick={() => void copy(m)} className="mt-1 inline-flex min-h-8 items-center gap-1 rounded px-1 text-xs text-muted hover:text-ink">
              {copied === m.id ? <Check className="size-3.5" aria-hidden="true" /> : <Copy className="size-3.5" aria-hidden="true" />}{copied === m.id ? 'Copied' : 'Copy answer'}
            </button>
          </div>
        ))}
        {busy && (
          <div className="flex items-center gap-2 text-sm text-muted">
            <span className="flex gap-1" aria-hidden="true">{[0, 150, 300].map((d) => <span key={d} className="size-1.5 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />)}</span>
            {videoId ? 'Reading the evidence' : 'Searching for evidence'}
          </div>
        )}
      </div>

      <form onSubmit={(e: FormEvent) => { e.preventDefault(); void ask(question) }} className="flex shrink-0 gap-2 border-t border-line p-3">
        <input value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={1000} dir="auto" placeholder="Type a question" aria-label="Your question" className="field" />
        <button className="btn btn-primary min-h-11 px-3" disabled={busy || !question.trim()} aria-label="Send question"><SendHorizontal className="size-5" /></button>
      </form>
    </aside>
  )
}
