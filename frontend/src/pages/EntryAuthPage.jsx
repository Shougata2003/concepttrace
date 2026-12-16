import { useEffect, useRef, useState } from "react";
import StatusBadge from "../components/StatusBadge.jsx";
import { getAuthConfig, googleSignIn, signIn, signUp } from "../services/api.js";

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

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function getPasswordStrengthHint(password) {
  if (!password) {
    return {
      text: "Minimum 8 characters",
      color: "var(--text-muted)",
    };
  }
  if (password.length < 8) {
    const remaining = 8 - password.length;
    return {
      text: `Minimum 8 characters (${remaining} more character${remaining === 1 ? "" : "s"} needed)`,
      color: "#fcd34d",
    };
  }
  if (password.length < 12) {
    return {
      text: "Meets minimum 8 characters — good length",
      color: "#7dd3fc",
    };
  }
  return {
    text: `Strong password length (${password.length} characters)`,
    color: "#6ee7b7",
  };
}

export default function EntryAuthPage({ onAuthenticated, onGuestEntry }) {
  const [mode, setMode] = useState("signin");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [role, setRole] = useState("student");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);

  const buildGoogleClientId = (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim();
  const [googleClientId, setGoogleClientId] = useState(buildGoogleClientId);

  const googleBtnRef = useRef(null);
  const redirectTimerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (redirectTimerRef.current) {
        window.clearTimeout(redirectTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (buildGoogleClientId) {
      return undefined;
    }
    let active = true;
    getAuthConfig()
      .then((cfg) => {
        if (active && cfg?.google_enabled && cfg?.google_client_id) {
          setGoogleClientId(String(cfg.google_client_id).trim());
        }
      })
      .catch(() => {
        // Keep Google button omitted when backend auth config cannot be reached.
      });
    return () => {
      active = false;
    };
  }, [buildGoogleClientId]);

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
          setSuccessMessage(null);
          try {
            const auth = await googleSignIn({
              credential: response.credential,
              role,
            });
            setSuccessMessage("Google sign-in verified. Entering workstation...");
            redirectTimerRef.current = window.setTimeout(() => {
              onAuthenticated(auth);
            }, 300);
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

    const existingScript = document.querySelector(
      'script[src="https://accounts.google.com/gsi/client"]'
    );
    if (existingScript) {
      existingScript.addEventListener("load", renderGoogleButton);
      return () => {
        cancelled = true;
        existingScript.removeEventListener("load", renderGoogleButton);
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

  const validateClientForm = () => {
    const trimmedEmail = email.trim();
    if (mode === "signup") {
      const trimmedName = fullName.trim();
      if (trimmedName.length < 2 || trimmedName.length > 80) {
        return "Full name must be between 2 and 80 characters.";
      }
    }
    if (!EMAIL_PATTERN.test(trimmedEmail)) {
      return "Please provide a valid email address.";
    }
    if (mode === "signup" && password.length < 8) {
      return "Password must be at least 8 characters long.";
    }
    if (!password) {
      return "Please enter your password.";
    }
    return null;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setSuccessMessage(null);

    const validationError = validateClientForm();
    if (validationError) {
      setError(validationError);
      return;
    }

    setLoading(true);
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
      setSuccessMessage(
        mode === "signup"
          ? "Account created! Entering ConceptTrace workstation..."
          : "Signed in! Entering ConceptTrace workstation..."
      );
      redirectTimerRef.current = window.setTimeout(() => {
        onAuthenticated(auth);
      }, 300);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const strengthHint = getPasswordStrengthHint(password);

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
            Supported Languages (Static AST &amp; CST Engine)
          </div>
          <div className="lang-strip" aria-label="Supported programming languages">
            {SUPPORTED_LANGUAGES.map((lang) => (
              <span
                key={lang.name}
                className={`lang-chip ${lang.live ? "lang-chip-active" : ""}`}
                title="Live static syntax and concept analyzer"
              >
                <span>{lang.name}</span>
                <span style={{ fontSize: "0.68rem", opacity: 0.85 }}>LIVE</span>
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
              setSuccessMessage(null);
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
              setSuccessMessage(null);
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

        {successMessage && (
          <div className="alert-box alert-success" role="status" style={{ marginBottom: "0.85rem" }}>
            {successMessage}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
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
                maxLength={80}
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
              Password
            </label>
            <div className="password-input-row">
              <input
                id="auth-password"
                type={showPassword ? "text" : "password"}
                className="input-field"
                style={{ width: "100%", flex: 1 }}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                aria-describedby={mode === "signup" ? "password-strength-hint" : undefined}
                required
              />
              <button
                type="button"
                className="btn password-toggle-btn"
                aria-label={showPassword ? "Hide password" : "Show password"}
                aria-pressed={showPassword}
                onClick={() => setShowPassword((prev) => !prev)}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {mode === "signup" && (
              <div
                id="password-strength-hint"
                aria-live="polite"
                style={{
                  marginTop: "0.35rem",
                  fontSize: "0.78rem",
                  fontWeight: 600,
                  color: strengthHint.color,
                }}
              >
                {strengthHint.text}
              </div>
            )}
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
          ) : null}

          <button type="button" className="btn btn-green" onClick={onGuestEntry}>
            Quick Judge / Guest Demo Entry →
          </button>
        </div>
      </section>
    </div>
  );
}
