import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props { area: string; resetKey?: unknown; children: ReactNode }

export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`${this.props.area} crashed`, error, info.componentStack)
  }

  componentDidUpdate(previous: Props) {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) this.setState({ failed: false })
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="panel m-4 p-6">
        <p className="font-semibold">{this.props.area} stopped working</p>
        <p className="mt-1 text-sm text-muted">Your saved analyses are not affected.</p>
        <button className="btn btn-quiet mt-4" onClick={() => this.setState({ failed: false })}>
          Try again
        </button>
      </div>
    )
  }
}
