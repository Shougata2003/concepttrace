import { Component } from "react";

const CONCEPTTRACE_STORAGE_KEYS = [
  "concepttrace_session",
  "concepttrace_theme",
];

function clearConceptTraceStorage() {
  try {
    for (const key of CONCEPTTRACE_STORAGE_KEYS) {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignore storage access restrictions.
  }
}

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
    };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      error: error || new Error("Unexpected interface rendering error."),
    };
  }

  componentDidCatch(error, info) {
    // eslint-disable-next-line no-console
    console.error(
      `[ConceptTrace ErrorBoundary: ${this.props.componentName || "App"}]`,
      error,
      info?.componentStack || ""
    );
  }

  handleRetry = () => {
    this.setState({ hasError: false, error: null });
    if (typeof this.props.onReset === "function") {
      this.props.onReset();
    }
  };

  handleResetSessionAndReload = () => {
    clearConceptTraceStorage();
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    const locationHint = this.props.componentName || "ConceptTrace Application";
    const errMsg =
      this.state.error?.message || "An unexpected runtime error interrupted rendering.";

    return (
      <div
        role="alert"
        style={{
          maxWidth: "680px",
          margin: "2.5rem auto",
          padding: "1.5rem",
          borderRadius: "12px",
          border: "1px solid var(--accent-red, #ef4444)",
          background: "var(--bg-panel, #111827)",
          color: "var(--text-primary, #e5e7eb)",
          fontFamily: "var(--font-sans, system-ui, sans-serif)",
        }}
      >
        <div
          style={{
            fontSize: "0.78rem",
            fontWeight: 700,
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            color: "var(--accent-red, #ef4444)",
            marginBottom: "0.35rem",
          }}
        >
          Component Recovery · {locationHint}
        </div>
        <h2 style={{ margin: "0 0 0.55rem", fontSize: "1.2rem" }}>
          Something went wrong rendering this view
        </h2>
        <p
          style={{
            margin: "0 0 1rem",
            padding: "0.65rem 0.85rem",
            borderRadius: "8px",
            background: "var(--bg-canvas, #0b0f19)",
            border: "1px solid var(--border-strong, #374151)",
            fontFamily: "var(--font-mono, monospace)",
            fontSize: "0.86rem",
            color: "#fca5a5",
            overflowWrap: "anywhere",
          }}
        >
          {String(errMsg)}
        </p>
        <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={this.handleRetry}
          >
            Retry / Reset View
          </button>
          <button
            type="button"
            className="btn"
            onClick={this.handleResetSessionAndReload}
          >
            Reset Local Session &amp; Reload
          </button>
        </div>
      </div>
    );
  }
}
