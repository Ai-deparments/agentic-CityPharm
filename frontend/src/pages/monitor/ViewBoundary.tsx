/* A view that throws while drawing (an answer of a shape it does not expect) shows the problem in its place, as the old
   page's views did inside their try/catch, instead of taking the whole monitor down with it. The next visit to the
   view draws it again. */
import { Component, type ReactNode } from "react";
import { Icon } from "../../components/Icon";
import { errorText } from "./bits";

interface Props {
  visit: number;
  title: string;
  children: ReactNode;
}

export class ViewBoundary extends Component<Props, { error: unknown; visit: number }> {
  state = { error: null as unknown, visit: this.props.visit };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  static getDerivedStateFromProps(props: Props, state: { error: unknown; visit: number }) {
    return props.visit !== state.visit ? { error: null, visit: props.visit } : null;
  }

  render() {
    if (this.state.error === null) return this.props.children;
    return (
      <div className="banner bad" role="alert">
        <Icon name="alert" className="i lg" />
        <div><b>{this.props.title}</b>{errorText(this.state.error)}</div>
      </div>
    );
  }
}
