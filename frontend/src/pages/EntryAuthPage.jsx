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

const FEATURE_LABELS = [
  "8-Language Code Diagnostics",
  "Step-by-Step Visual Simulator",
  "Logic & Edge-Case Tracing",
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
        width: 380,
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
    <div className="cover-shell">
      <header className="cover-hero">
        <div className="cover-brand-row">
          <div className="cover-brand-mark" aria-hidden="true">
            CT
          </div>
          <h2 className="cover-hero-title">ConceptTrace</h2>
        </div>

        <p className="cover-hero-tagline">
          Write or paste code in 8 languages, visualize execution step-by-step, and verify deep logic.
        </p>

        <div className="lang-strip" aria-label="Supported programming languages">
          {SUPPORTED_LANGUAGES.map((lang) => (
            <span key={lang} className="lang-chip">
              {lang}
            </span>
          ))}
        </div>
      </header>

      <section className="cover-auth-card" aria-label="Account access">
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
                  fontSize: "0.82rem",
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
            style={{ width: "100%", padding: "0.68rem 1rem", fontSize: "0.95rem" }}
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
            style={{ width: "100%", padding: "0.65rem 1rem", fontSize: "0.95rem" }}
            onClick={onGuestEntry}
          >
            Continue as Guest →
          </button>
        </div>
      </section>

      <div className="cover-feature-strip" aria-label="Platform capabilities">
        {FEATURE_LABELS.map((label, idx) => (
          <span key={label} style={{ display: "inline-flex", alignItems: "center", gap: "1.25rem" }}>
            <span>{label}</span>
            {idx < FEATURE_LABELS.length - 1 && (
              <span className="cover-feature-dot" aria-hidden="true">
                ·
              </span>
            )}
          </span>
        ))}
      </div>
    </div>
  );
}
