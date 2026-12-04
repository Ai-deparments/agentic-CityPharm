/* What the old panel did when drawing a question threw (monitor.js openItem: renderDetail inside the try, its catch
   drew the panel's own .banner.bad with the message): the panel shows why, and the rest of the page stays. The next
   reading of the question (`reset`: another object) or another question draws it again. */
import { Component, type ReactNode } from "react";
import { Icon } from "../../../components/Icon";
import { errorText } from "../bits";

interface Props {
  /** What is drawn: when it changes (a new reading), the panel tries again. */
  reset: unknown;
  children: ReactNode;
}

interface State {
  reset: unknown;
  failed: boolean;
  error: unknown;
}

export class Boundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { reset: props.reset, failed: false, error: null };
  }

  static getDerivedStateFromError(error: unknown): Partial<State> {
    return { failed: true, error };
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.reset !== state.reset ? { reset: props.reset, failed: false, error: null } : null;
  }

  render(): ReactNode {
    return this.state.failed ? <ErrorBanner text={errorText(this.state.error)} /> : this.props.children;
  }
}

/** Why the question cannot be shown (monitor.js: the body's `.banner.bad`): it could not be read, or not drawn. */
export function ErrorBanner({ text }: { text: string }) {
  return (
    <div className="banner bad">
      <Icon name="alert" className="i lg" />
      <div>{text}</div>
    </div>
  );
}
