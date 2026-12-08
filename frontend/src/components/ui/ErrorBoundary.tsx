import { Component, type ReactNode } from "react";
import { ErrorState } from "./States";

/** Last line of defence: a rendering bug in one page shows an error card instead of a blank screen. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }
  render() {
    if (this.state.error) return <ErrorState error={new Error(`This view failed to render: ${this.state.error.message}`)} onRetry={() => this.setState({ error: null })} />;
    return this.props.children;
  }
}
