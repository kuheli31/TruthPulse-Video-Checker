import { ErrorBoundary } from './components/ErrorBoundary'
import { ToastProvider } from './components/Toasts'
import { useRoute } from './hooks/useRoute'
import LandingPage from './pages/LandingPage'
import WorkspacePage from './pages/WorkspacePage'

export default function App() {
  const { inApp, videoId, go } = useRoute()
  return (
    <ErrorBoundary area="TruthPulse Video">
      <ToastProvider>
        {inApp ? <WorkspacePage videoId={videoId} go={go} /> : <LandingPage onStart={() => go('/app')} />}
      </ToastProvider>
    </ErrorBoundary>
  )
}
