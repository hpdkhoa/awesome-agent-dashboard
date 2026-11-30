import { Component, type ErrorInfo, type ReactNode } from "react";

// A crash on the page shows what broke, never a white page (the owner's words, 2026-11-30: "the dashboard loaded all
// white so there are something wrong with it"; twice the cause could only be read from the browser's console). The
// text is selectable, with a Copy button, so the owner can hand it over as it is.
type State = { error: Error | null; where: string };

export class Crash extends Component<{ children: ReactNode }, State> {
  state: State = { error: null, where: "" };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(_error: Error, info: ErrorInfo): void {
    this.setState({ where: info.componentStack ?? "" });
  }

  render() {
    const { error, where } = this.state;
    if (!error) return this.props.children;
    const text = `${error.name}: ${error.message}\n\n${error.stack ?? ""}\n\nIn:${where}\n\nBuild: ${document.querySelector("script[src*='assets/index-']")?.getAttribute("src") ?? "?"}\nAt: ${new Date().toISOString()}`;
    return (
      <main className="card" style={{ maxWidth: 900 }}>
        <h1>The dashboard hit an error</h1>
        <p className="bad">{error.name}: {error.message}</p>
        <div className="actions">
          <button className="primary" onClick={() => location.reload()}>Reload</button>
          <button onClick={() => navigator.clipboard?.writeText(text)}>Copy the error</button>
        </div>
        <details open>
          <summary className="small">What broke (select or copy this for the fix)</summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap", userSelect: "text" }}>{text}</pre>
        </details>
      </main>
    );
  }
}
