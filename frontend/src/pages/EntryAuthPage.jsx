import { useEffect, useRef, useState } from "react";
import StatusBadge from "../components/StatusBadge.jsx";
import { googleSignIn, signIn, signUp } from "../services/api.js";

const SUPPORTED_LANGUAGES = [
  { name: "Python", live: true },
  { name: "C", live: true },
  { name: "C++", live: true },
  { name: "Java", live: true },
  { name: "JavaScript", live: true },
  { name: "Rust", live: true },
  { name: "Go", live: true },
  { name: "TypeScript", live: true },
];

const AST_GUARANTEES = [
  {
    title: "Static AST & Tree-sitter CST Only (Zero Execution)",
    detail: "Submitted code is inspected solely via Python ast.parse and Tree-sitter CSTs — never eval, exec, or subprocesses.",
  },
  {
    title: "Bounded Parser Guardrails",
    detail: "Rejects null bytes and caps submissions at 16 KB, 300 lines, 1,500 AST nodes, and 40 levels of nesting.",
  },
  {
    title: "Controlled Counterfactuals",
    detail: "AST NodeTransformer mutations verify exact invariants (e.g. while temp.next → while temp is not None).",
  },
  {
    title: "Auditable Evidence Graph",
    detail: "Every verdict links back to exact source line spans, rubric invariants, and educator review overrides.",
  },
];

export default function EntryAuthPage({ onAuthenticated, onGuestEntry }) {
  const [mode, setMode] = useState("signin");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("student");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [googleNotice, setGoogleNotice] = useState(null);

  const googleBtnRef = useRef(null);
  const googleClientId = import.meta.env.VITE_GOOGLE_CLIENT_ID || "";

  useEffect(() => {
    if (!googleClientId || !googleBtnRef.current) {
      return undefined;
    }

    let cancelled = false;

    const renderGoogleButton = () => {
      if (cancelled || !window.google?.accounts?.id || !googleBtnRef.current) {
        return;
      }
      window.google.accounts.id.initialize({
        client_id: googleClientId,
        callback: async (response) => {
          if (!response?.credential) {
            return;
          }
          setLoading(true);
          setError(null);
          try {
            const auth = await googleSignIn({
              credential: response.credential,
              role,
            });
            onAuthenticated(auth);
          } catch (err) {
            setError(err.message);
          } finally {
            setLoading(false);
          }
        },
      });
      googleBtnRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: "filled_black",
        size: "large",
        width: 340,
        text: "continue_with",
      });
    };

    if (window.google?.accounts?.id) {
      renderGoogleButton();
      return () => {
        cancelled = true;
      };
    }

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = renderGoogleButton;
    document.head.appendChild(script);

    return () => {
      cancelled = true;
    };
  }, [googleClientId, role, onAuthenticated]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setGoogleNotice(null);

    try {
      const auth =
        mode === "signup"
          ? await signUp({
              full_name: fullName.trim(),
              email: email.trim(),
              password,
              role,
            })
          : await signIn({
              email: email.trim(),
              password,
            });
      onAuthenticated(auth);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="entry-grid">
      <section className="panel" aria-labelledby="entry-overview-heading">
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.65rem", flexWrap: "wrap" }}>
          <StatusBadge status="CONFIRMED" labelOverride="Hackfinity 2026 · Intelligence & Education" />
          <StatusBadge status="COUNTERFACTUAL" labelOverride="Deterministic AST Core" />
        </div>

        <h2 id="entry-overview-heading" className="panel-title" style={{ fontSize: "1.35rem", marginBottom: "0.5rem" }}>
          Verify Causal Code Comprehension Beyond Surface Paraphrasing
        </h2>
        <p style={{ margin: "0 0 1rem", fontSize: "0.92rem", color: "var(--text-secondary)" }}>
          ConceptTrace inspects student submissions using static AST analysis, generates controlled
          counterfactual code mutations, and adapts follow-up execution traces into an auditable
          Evidence Graph for students and educators.
        </p>

        <div style={{ marginBottom: "1.15rem" }}>
          <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)", marginBottom: "0.45rem" }}>
            Supported Languages (V1 AST Engine + Roadmap)
          </div>
          <div className="lang-strip" aria-label="Supported programming languages">
            {SUPPORTED_LANGUAGES.map((lang) => (
              <span
                key={lang.name}
                className={`lang-chip ${lang.live ? "lang-chip-active" : ""}`}
                title={lang.live ? "Live static AST engine in V1" : "Planned language target"}
              >
                <span>{lang.name}</span>
                <span style={{ fontSize: "0.68rem", opacity: 0.85 }}>
                  {lang.live ? "LIVE" : "SOON"}
                </span>
              </span>
            ))}
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)" }}>
            Verifiable AST &amp; Security Guarantees
          </div>
          {AST_GUARANTEES.map((item) => (
            <div key={item.title} className="evidence-item">
              <strong style={{ fontSize: "0.86rem", color: "var(--text-primary)" }}>
                {item.title}
              </strong>
              <p style={{ margin: "0.2rem 0 0", fontSize: "0.81rem", color: "var(--text-secondary)" }}>
                {item.detail}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="panel" aria-labelledby="entry-auth-heading">
        <div className="panel-header">
          <h2 id="entry-auth-heading" className="panel-title">
            Workstation Access
          </h2>
          <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            PBKDF2 + HMAC Session Auth
          </span>
        </div>

        <div className="auth-tabs" role="tablist" aria-label="Authentication mode">
          <button
            type="button"
            role="tab"
            className="auth-tab"
            aria-selected={mode === "signin"}
            onClick={() => {
              setMode("signin");
              setError(null);
            }}
          >
            Sign In
          </button>
          <button
            type="button"
            role="tab"
            className="auth-tab"
            aria-selected={mode === "signup"}
            onClick={() => {
              setMode("signup");
              setError(null);
            }}
          >
            Create Account
          </button>
        </div>

        {error && (
          <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.85rem" }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {mode === "signup" && (
            <div>
              <label
                htmlFor="auth-full-name"
                style={{ display: "block", fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.3rem" }}
              >
                Full Name
              </label>
              <input
                id="auth-full-name"
                type="text"
                className="input-field"
                style={{ width: "100%" }}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g. Aanya Sharma"
                required
              />
            </div>
          )}

          <div>
            <label
              htmlFor="auth-email"
              style={{ display: "block", fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.3rem" }}
            >
              Email ID
            </label>
            <input
              id="auth-email"
              type="email"
              className="input-field"
              style={{ width: "100%" }}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@university.edu"
              required
            />
          </div>

          <div>
            <label
              htmlFor="auth-password"
              style={{ display: "block", fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.3rem" }}
            >
              Password {mode === "signup" ? "(min 8 characters)" : ""}
            </label>
            <input
              id="auth-password"
              type="password"
              className="input-field"
              style={{ width: "100%" }}
              minLength={mode === "signup" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              required
            />
          </div>

          {mode === "signup" && (
            <div>
              <span
                style={{ display: "block", fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.35rem" }}
              >
                Account Role
              </span>
              <div className="role-toggle" role="group" aria-label="Select role">
                <button
                  type="button"
                  className={`btn ${role === "student" ? "btn-primary" : ""}`}
                  onClick={() => setRole("student")}
                >
                  Student
                </button>
                <button
                  type="button"
                  className={`btn ${role === "educator" ? "btn-primary" : ""}`}
                  onClick={() => setRole("educator")}
                >
                  Educator
                </button>
              </div>
            </div>
          )}

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading
              ? "Authenticating..."
              : mode === "signup"
                ? "Create Account & Enter Workstation"
                : "Sign In to Workstation"}
          </button>
        </form>

        <div className="divider-line">or</div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          {googleClientId ? (
            <div ref={googleBtnRef} style={{ display: "flex", justifyContent: "center" }} />
          ) : (
            <button
              type="button"
              className="btn"
              onClick={() =>
                setGoogleNotice(
                  "Google Sign-In requires VITE_GOOGLE_CLIENT_ID on the frontend and GOOGLE_CLIENT_ID on the backend. Use Email Sign-In or Quick Judge / Guest Demo Entry below."
                )
              }
            >
              Continue with Google
            </button>
          )}

          {googleNotice && (
            <div className="alert-box alert-amber" role="status">
              {googleNotice}
            </div>
          )}

          <button type="button" className="btn btn-green" onClick={onGuestEntry}>
            Quick Judge / Guest Demo Entry →
          </button>
        </div>
      </section>
    </div>
  );
}
