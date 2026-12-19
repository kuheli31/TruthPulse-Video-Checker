export function mmss(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

export const span = (start: number, end: number) => `${mmss(start)}-${mmss(end)}`

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return 'Date unknown'
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

const english = new Intl.DisplayNames(['en'], { type: 'language', fallback: 'none' })

export function languageName(code: string | null | undefined): string {
  if (!code) return 'Unknown language'
  try {
    return english.of(code) ?? code
  } catch {
    return code
  }
}

const CODES = (
  'aa ab ae af ak am an ar as av ay az ba be bg bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de ' +
  'dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia ' +
  'id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo ' +
  'lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn nr nv ny oc oj om or os pa pi pl ps ' +
  'pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl ' +
  'tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu'
).split(' ')

// Browsers use newer names for some languages; keep the familiar ones searchable too.
const ALIASES: Record<string, string> = {
  bn: 'Bengali', or: 'Oriya', my: 'Myanmar', fa: 'Farsi', he: 'Ivrit', ps: 'Pushto', ky: 'Kirghiz',
  ug: 'Uighur', si: 'Singhalese', el: 'Modern Greek', nl: 'Flemish', ro: 'Moldovan', zh: 'Mandarin',
}

export interface Language { code: string; name: string; native: string; alias: string }

/** Every ISO 639-1 language, with its English and own name. Built on first use. */
let cached: Language[] | null = null
export function allLanguages(): Language[] {
  cached ??= CODES.map((code) => {
    let native = ''
    try {
      native = new Intl.DisplayNames([code], { type: 'language', fallback: 'none' }).of(code) ?? ''
    } catch { /* the browser does not know this language's own name */ }
    const name = languageName(code)
    return { code, name, native: native.toLowerCase() === name.toLowerCase() ? '' : native, alias: ALIASES[code] ?? '' }
  }).sort((a, b) => a.name.localeCompare(b.name))
  return cached
}

export function youtubeId(url: string | null): string | null {
  if (!url) return null
  const match = url.match(
    /^https?:\/\/(?:(?:www|m|music)\.)?(?:youtu\.be\/|youtube\.com\/(?:(?:shorts|embed|live|v)\/|watch\?(?:[^#]*&)?v=))([\w-]{11})/,
  )
  return match?.[1] ?? null
}
