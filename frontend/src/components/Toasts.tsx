import { CircleAlert, CircleCheck, X } from 'lucide-react'
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'

type Kind = 'success' | 'error'
interface Toast { id: number; kind: Kind; text: string }

const ToastContext = createContext<(text: string, kind?: Kind) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(0)
  const dismiss = (id: number) => setToasts((all) => all.filter((t) => t.id !== id))
  const show = useCallback((text: string, kind: Kind = 'success') => {
    const id = nextId.current++
    setToasts((all) => [...all.filter((t) => t.text !== text).slice(-2), { id, kind, text }])
    setTimeout(() => dismiss(id), kind === 'error' ? 8000 : 3500)
  }, [])
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-20 sm:bottom-4 z-50 flex flex-col items-center gap-2">
        {toasts.map(({ id, kind, text }) => (
          <div key={id} className="panel pointer-events-auto flex max-w-md animate-rise items-center gap-3 py-2 pl-4 pr-2 text-sm shadow-xl">
            {kind === 'error'
              ? <CircleAlert className="size-5 shrink-0 text-false" aria-label="Error" />
              : <CircleCheck className="size-5 shrink-0 text-current-v" aria-label="Success" />}
            <span>{text}</span>
            <button className="icon-btn size-8" onClick={() => dismiss(id)} aria-label="Dismiss"><X className="size-4" /></button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
