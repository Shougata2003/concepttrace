import { useEffect, useRef, useState } from "react";
import { getAuthConfig, googleSignIn, signIn, signUp } from "../services/api.js";

const SUPPORTED_LANGUAGES = [
  "Python",
  "C",
  "C++",
  "Java",
  "JavaScript",
  "Rust",
  "Go",
  "TypeScript",
];

const OVERVIEW_CARDS = [
  {
    id: "what",
    kicker: "What It Is",
    title: "Multi-Language Code Lab",
    body: "A browser-based code analyzer and step-by-step execution simulator for students, developers, and educators.",
  },
  {
    id: "why",
    kicker: "Why Use It",
    title: "See Beyond Output",
    body: "Catch syntax and logic bugs early, watch variables change line by line, and verify edge-case behavior.",
  },
  {
    id: "how-it-works",
    kicker: "How It Works",
    title: "3-Step Workflow",
    body: "1. Write or paste code → 2. Check Right vs. Wrong diagnostics → 3. Step through visual execution.",
  },
];

const CORE_FUNCTIONS = [
  {
    num: "01",
    title: "8-Language Code Diagnostics",
    body: "Instant static syntax and logic checks across Python, C, C++, Java, JavaScript, Rust, Go, and TypeScript.",
  },
  {
    num: "02",
    title: "Step-by-Step Visual Simulator",
    body: "Color-coded line spotlight showing starts, conditions, loops, variable updates, and stdout output.",
  },
  {
    num: "03",
    title: "Editable Live Sandbox",
    body: "Paste, edit, and re-simulate any snippet directly inside the simulator with Play, Next Step, and speed controls.",
  },
  {
    num: "04",
    title: "Logic & Edge-Case Reports",
    body: "Line-referenced \"What's Right & What's Wrong\" summaries and boundary probes for deep verification.",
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
      color: "var(--accent-amber)",
    };
  }
  if (password.length < 12) {
    return {
      text: "Meets minimum 8 characters — good length",
      color: "var(--accent-blue)",
    };
  }
  return {
    text: `Strong password length (${password.length} characters)`,
    color: "var(--accent-green)",
  };
}

export default function EntryAuthPage({
  authTabRequest,
  onRequestAuthTab,
  onAuthenticated,
  onGuestEntry,
}) {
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
    if (!authTabRequest?.seq) {
      return;
    }
    setMode(authTabRequest.mode);
    setError(null);
    setSuccessMessage(null);
    const panel = document.getElementById("auth-panel");
    if (panel) {
      panel.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [authTabRequest]);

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
        // Omit Google Sign-In when runtime config is unavailable.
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
            setSuccessMessage("Signed in! Opening workspace...");
            redirectTimerRef.current = window.setTimeout(() => {
              onAuthenticated(auth);
            }, 250);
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
        width: 390,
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
          ? "Account created! Opening workspace..."
          : "Signed in! Opening workspace..."
      );
      redirectTimerRef.current = window.setTimeout(() => {
        onAuthenticated(auth);
      }, 250);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const strengthHint = getPasswordStrengthHint(password);

  return (
    <div className="landing-page">
      {/* Section 1: Centered Hero */}
      <section className="landing-hero" aria-labelledby="hero-heading">
        <h2 id="hero-heading" className="landing-hero-title">
          Understand Code Execution, Line by Line
        </h2>

        <p className="landing-hero-subtitle">
          Write or paste code in 8 languages, inspect instant diagnostics, and visualize every step of execution.
        </p>

        <div className="landing-cta-row">
          <button
            type="button"
            className="btn btn-primary btn-hero"
            onClick={() => onRequestAuthTab("signup")}
          >
            Start Coding Free →
          </button>
          <button
            type="button"
            className="btn btn-hero"
            onClick={onGuestEntry}
          >
            Continue as Guest
          </button>
        </div>

        <div id="languages" className="landing-lang-line" aria-label="Supported languages">
          {SUPPORTED_LANGUAGES.join(" · ")}
        </div>
      </section>

      {/* Section 2: What · Why · How */}
      <section className="landing-section" aria-label="Platform overview">
        <div className="grid-3">
          {OVERVIEW_CARDS.map((card) => (
            <article key={card.id} id={card.id} className="landing-card">
              <span className="landing-card-kicker">{card.kicker}</span>
              <h3 className="landing-card-title">{card.title}</h3>
              <p className="landing-card-body">{card.body}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Section 3: Core Functions */}
      <section id="functions" className="landing-section" aria-labelledby="functions-heading">
        <h3 id="functions-heading" className="landing-section-heading">
          Core Functions
        </h3>
        <div className="grid-4">
          {CORE_FUNCTIONS.map((feat) => (
            <article key={feat.num} className="landing-card">
              <span className="landing-card-kicker">{feat.num}</span>
              <h4 className="landing-card-title">{feat.title}</h4>
              <p className="landing-card-body">{feat.body}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Section 4: Account Access Card */}
      <section className="cover-auth-section" aria-labelledby="auth-heading">
        <div id="auth-panel" className="cover-auth-card">
          <h3 id="auth-heading" className="landing-card-title" style={{ marginBottom: "1rem", textAlign: "center" }}>
            Access Your Workspace
          </h3>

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
            <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.9rem" }}>
              {error}
            </div>
          )}

          {successMessage && (
            <div className="alert-box alert-success" role="status" style={{ marginBottom: "0.9rem" }}>
              {successMessage}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
            {mode === "signup" && (
              <div>
                <label htmlFor="auth-full-name" className="cover-form-label">
                  Full Name
                </label>
                <input
                  id="auth-full-name"
                  type="text"
                  className="input-field cover-input"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                  maxLength={80}
                  required
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className="cover-form-label">
                Email
              </label>
              <input
                id="auth-email"
                type="email"
                className="input-field cover-input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@example.com"
                required
              />
            </div>

            <div>
              <label htmlFor="auth-password" className="cover-form-label">
                Password
              </label>
              <div className="password-input-row">
                <input
                  id="auth-password"
                  type={showPassword ? "text" : "password"}
                  className="input-field cover-input"
                  style={{ flex: 1 }}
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
                    fontSize: "0.84rem",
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
                <span className="cover-form-label">Role (optional)</span>
                <div className="role-toggle" role="group" aria-label="Select role">
                  <button
                    type="button"
                    className={`btn ${role === "student" ? "btn-primary" : ""}`}
                    onClick={() => setRole("student")}
                  >
                    Developer / Student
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

            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: "100%", padding: "0.7rem 1rem", fontSize: "0.96rem" }}
              disabled={loading}
            >
              {loading
                ? "Please wait..."
                : mode === "signup"
                  ? "Create Account"
                  : "Sign In"}
            </button>
          </form>

          <div className="divider-line">or</div>

          <div style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
            {googleClientId ? (
              <div ref={googleBtnRef} style={{ display: "flex", justifyContent: "center" }} />
            ) : null}

            <button
              type="button"
              className="btn"
              style={{ width: "100%", padding: "0.66rem 1rem", fontSize: "0.95rem" }}
              onClick={onGuestEntry}
            >
              Continue as Guest →
            </button>
          </div>
        </div>
      </section>

      {/* Section 5: Platform Footer */}
      <footer className="platform-footer">
        <div className="footer-grid">
          <div>
            <h4 className="footer-heading">Platform</h4>
            <ul className="footer-list">
              <li><a href="#what" className="footer-link">What</a></li>
              <li><a href="#why" className="footer-link">Why</a></li>
              <li><a href="#how-it-works" className="footer-link">How It Works</a></li>
              <li><a href="#functions" className="footer-link">Functions</a></li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Languages</h4>
            <ul className="footer-list">
              <li>Python</li>
              <li>C / C++</li>
              <li>Java</li>
              <li>JS / TS</li>
              <li>Rust / Go</li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Workspace</h4>
            <ul className="footer-list">
              <li>
                <button type="button" className="footer-link" onClick={onGuestEntry}>
                  Code Analyzer
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={onGuestEntry}>
                  Step Simulator
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={onGuestEntry}>
                  Logic Reports
                </button>
              </li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Access</h4>
            <ul className="footer-list">
              <li>
                <button type="button" className="footer-link" onClick={() => onRequestAuthTab("signin")}>
                  Sign In
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={() => onRequestAuthTab("signup")}>
                  Create Account
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={onGuestEntry}>
                  Guest Mode
                </button>
              </li>
            </ul>
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 ConceptTrace</span>
          <span>Code Diagnostics · Visual Execution Simulator · Logic Lab</span>
        </div>
      </footer>
    </div>
  );
}
