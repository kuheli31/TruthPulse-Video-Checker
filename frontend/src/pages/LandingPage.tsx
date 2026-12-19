import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { LandingFallback } from '../components/LandingFallback'
import { Logo } from '../components/Logo'

export default function LandingPage({ onStart }: { onStart: () => void }) {
  const [gif, setGif] = useState<'loading' | 'ready' | 'missing'>('loading')
  const [leaving, setLeaving] = useState(false)
  // An animated GIF cannot be paused, so people who reduce motion get the still fallback.
  const [reducedMotion] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  // Phones in data-saver mode skip the 3.7 MB GIF.
  const [saveData] = useState(() =>
    Boolean((navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData))

  function start() {
    if (leaving) return
    setLeaving(true)
    setTimeout(onStart, reducedMotion ? 0 : 320)
  }

  return (
    <main className={`dark relative flex min-h-dvh items-center justify-center overflow-hidden bg-[#0a1020] p-5 text-[#eef2fb] transition duration-300 ${leaving ? 'scale-[1.030] opacity-0' : ''}`}>
      {gif !== 'ready' && <LandingFallback />}
      {!reducedMotion && !saveData && gif !== 'missing' && (
        <img
          src="/hero-loop.gif" alt="" onLoad={() => setGif('ready')} onError={() => setGif('missing')}
          className={`absolute inset-0 size-full object-cover transition-opacity duration-500 ${gif === 'ready' ? 'opacity-100' : 'opacity-0'}`}
        />
      )}
      <div className="absolute inset-0 bg-[#0a1020]/45" />
      <section className="relative w-full max-w-lg animate-rise rounded-3xl border border-white/20 bg-[#0a1020]/70 px-6 py-10 text-center shadow-2xl backdrop-blur-md sm:backdrop-blur-xl sm:px-12 sm:py-12 short:py-6">
        <Logo className="mx-auto size-14 short:size-11" />
        <h1 className="mt-5 text-balance text-4xl font-extrabold tracking-tight sm:text-5xl">TruthPulse Video</h1>
        <p className="mx-auto mt-4 max-w-sm text-pretty text-lg text-[#ccd6ec]">
          See which moments of a short video are true, false or just old news, in any language.
        </p>
        <button
          onClick={start}
          className="group mt-8 short:mt-5 inline-flex min-h-14 animate-[glow_2.400s_ease-out_infinite] items-center gap-3 rounded-full bg-brand px-8 text-lg font-bold text-white transition-transform duration-200 hover:scale-105 active:scale-100"
        >
          Get Started
          <ArrowRight className="size-5 transition-transform duration-200 group-hover:translate-x-1.5" aria-hidden="true" />
        </button>
      </section>
    </main>
  )
}
