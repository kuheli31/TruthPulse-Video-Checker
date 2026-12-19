import { FileVideo } from 'lucide-react'
import { useEffect, useRef, type MutableRefObject } from 'react'
import type { Video } from '../api/types'
import { youtubeId } from '../lib/format'

interface YTPlayer {
  seekTo: (seconds: number, allowSeekAhead: boolean) => void
  playVideo: () => void
  getCurrentTime?: () => number
  destroy: () => void
}
declare global {
  interface Window {
    YT?: { Player: new (element: HTMLElement, options: object) => YTPlayer; loaded?: number }
    onYouTubeIframeAPIReady?: () => void
  }
}

let youtubeApi: Promise<void> | null = null
function loadYouTubeApi(): Promise<void> {
  youtubeApi ??= new Promise((resolve) => {
    if (window.YT?.loaded) return resolve()
    window.onYouTubeIframeAPIReady = () => resolve()
    const script = document.createElement('script')
    script.src = 'https://www.youtube.com/iframe_api'
    document.head.append(script)
  })
  return youtubeApi
}

export type Seek = (seconds: number) => void

/** In the one-column layout the video is often scrolled away when a timestamp is tapped. */
export function showPlayer() {
  const player = document.getElementById('player')
  if (player && player.getBoundingClientRect().top < 0) player.scrollIntoView({ behavior: 'smooth' })
}

interface Props {
  video: Video
  localUrl: string | null
  seekRef: MutableRefObject<Seek | null>
  onTime: (seconds: number) => void
  onAttach: (file: File) => void
}

function YouTubePlayer({ id, title, seekRef, onTime }: { id: string; title: string } & Pick<Props, 'seekRef' | 'onTime'>) {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let player: YTPlayer | null = null
    let timer = 0
    let cancelled = false
    void loadYouTubeApi().then(() => {
      if (cancelled || !host.current || !window.YT) return
      const target = document.createElement('div')
      host.current.replaceChildren(target)
      player = new window.YT.Player(target, {
        videoId: id, width: '100%', height: '100%', host: 'https://www.youtube-nocookie.com',
        playerVars: { playsinline: 1, rel: 0 },
        events: {
          onReady: () => {
            if (cancelled || !player) return
            const ready = player
            seekRef.current = (seconds) => { ready.seekTo(seconds, true); ready.playVideo() }
            timer = window.setInterval(() => onTime(ready.getCurrentTime?.() ?? 0), 250)
          },
        },
      })
    })
    return () => {
      cancelled = true
      clearInterval(timer)
      seekRef.current = null
      player?.destroy()
    }
  }, [id, onTime, seekRef])
  return <div ref={host} title={title} className="size-full" />
}

export function VideoPlayer({ video, localUrl, seekRef, onTime, onAttach }: Props) {
  const element = useRef<HTMLVideoElement>(null)
  const youtube = youtubeId(video.source_url)
  const src = localUrl ?? (video.source_type === 'url' && !youtube ? video.source_url : null)

  useEffect(() => {
    if (!src) return
    seekRef.current = (seconds) => {
      const player = element.current
      if (!player) return
      player.currentTime = seconds
      void player.play().catch(() => { /* autoplay blocked: the frame still moves */ })
    }
    return () => { seekRef.current = null }
  }, [src, seekRef])

  // timeupdate fires about four times a second, which is enough to follow claims.
  if (src) {
    return (
      <video
        ref={element} src={src} controls playsInline aria-label={video.title}
        onTimeUpdate={(e) => onTime(e.currentTarget.currentTime)}
        className="max-h-[56vh] w-full rounded-xl bg-black"
      />
    )
  }
  if (youtube) {
    const vertical = video.source_url?.includes('/shorts/')
    return (
      <div className={`mx-auto overflow-hidden rounded-xl bg-black ${vertical ? 'aspect-[9/16] max-h-[56vh]' : 'aspect-video w-full'}`}>
        <YouTubePlayer id={youtube} title={video.title} seekRef={seekRef} onTime={onTime} />
      </div>
    )
  }
  return (
    <label className="flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-line px-4 py-10 text-center transition hover:bg-raised has-focus-visible:outline-2">
      <FileVideo className="size-8 text-muted" aria-hidden="true" />
      <span className="mt-2 font-semibold">Open the original file to play it here</span>
      <span className="mt-1 text-sm text-muted">Uploads are deleted from the server after checking. This file stays on your device.</span>
      <input type="file" accept="video/*" className="sr-only" onChange={(e) => e.target.files?.[0] && onAttach(e.target.files[0])} />
    </label>
  )
}
