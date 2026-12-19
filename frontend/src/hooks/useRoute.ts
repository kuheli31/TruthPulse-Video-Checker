import { useCallback, useEffect, useState } from 'react'

const read = () => ({
  inApp: window.location.pathname.startsWith('/app'),
  videoId: new URLSearchParams(window.location.search).get('video'),
})

/** Two views and one optional video id do not need a router library. */
export function useRoute() {
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const sync = () => setRoute(read())
    window.addEventListener('popstate', sync)
    return () => window.removeEventListener('popstate', sync)
  }, [])
  const go = useCallback((path: string) => {
    window.history.pushState(null, '', path)
    setRoute(read())
    window.scrollTo(0, 0)
  }, [])
  return { ...route, go }
}
