/** An error boundary: when a child throws while it is drawn, the fallback takes its place
 * and the rest of the page goes on. A change of `key` starts it afresh. */
import { Component, type ComponentChildren } from "preact";

export interface BoundaryProps {
  readonly children?: ComponentChildren;
  /** `again` draws the children anew. */
  readonly fallback: (again: () => void) => ComponentChildren;
  readonly onError?: (error: unknown) => void;
}

export class Boundary extends Component<BoundaryProps, { broken: boolean }> {
  override state = { broken: false };

  override componentDidCatch(error: unknown): void {
    this.setState({ broken: true });
    this.props.onError?.(error);
  }

  private readonly again = (): void => this.setState({ broken: false });

  override render(): ComponentChildren {
    return this.state.broken ? this.props.fallback(this.again) : this.props.children;
  }
}
