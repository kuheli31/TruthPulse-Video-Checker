const CAPTIONS: [text: string, lang: string, left: string, top: string, delay: number][] = [
  ['Is this happening now?', 'en', '7%', '18%', 0],
  ['क्या यह खबर सच है?', 'hi', '74%', '14%', 1.6],
  ['এই ভিডিওটি কবেকার?', 'bn', '72%', '62%', 3.1],
  ['¿Cuándo ocurrió esto?', 'es', '11%', '64%', 4.4],
  ['هل هذا الخبر صحيح؟', 'ar', '81%', '38%', 5.8],
  ['これは本当ですか?', 'ja', '4%', '41%', 2.4],
]

/** Pure CSS loop shown when hero-loop.gif is missing, loading, or motion is reduced. */
export function LandingFallback() {
  return (
    <div aria-hidden="true" className="absolute inset-0 overflow-hidden bg-[#0f1a36]">
      <div className="absolute inset-x-0 bottom-0 flex h-[34dvh] items-end gap-1 px-1 sm:gap-2">
        {Array.from({ length: 56 }, (_, i) => (
          <span
            key={i} className="flex-1 origin-bottom animate-[wave_2.200s_ease-in-out_infinite] rounded-t-full bg-[#2f6fb0]"
            style={{ height: `${25 + ((i * 37) % 70)}%`, animationDelay: `${-((i * 7) % 22) / 10}s` }}
          />
        ))}
      </div>
      <div className="absolute inset-x-0 top-0 h-28 animate-[sweep_7s_ease-in-out_infinite] border-b-2 border-brand bg-brand/10" />
      {CAPTIONS.map(([text, lang, left, top, delay]) => (
        <span
          key={lang} lang={lang} style={{ left, top, animationDelay: `${-delay}s` }}
          className="absolute hidden animate-[drift_9s_ease-in-out_infinite] rounded-md border-l-4 border-brand bg-[#223157] px-4 py-2.5 text-base text-[#eef2fb] md:block"
        >
          {text}
        </span>
      ))}
    </div>
  )
}
