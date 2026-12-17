import { useEffect, useRef, useState } from "react";
import { getAuthConfig, googleSignIn, signIn, signUp } from "../services/api.js";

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

export default function AuthModal({
  isOpen,
  initialMode = "signin",
  onClose,
  onAuthenticated,
  onGuestEntry,
  showGuestOption = true,
}) {
  const [mode, setMode] = useState(initialMode);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [role, setRole] = useState("student");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);
  const [googleClientId, setGoogleClientId] = useState(
    (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim()
  );

  const googleBtnRef = useRef(null);
  const redirectTimerRef = useRef(null);

  useEffect(() => {
    setMode(initialMode || "signin");
    setError(null);
    setSuccessMessage(null);
  }, [initialMode, isOpen]);

  useEffect(() => {
    return () => {
      if (redirectTimerRef.current) {
        window.clearTimeout(redirectTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose?.();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (googleClientId) {
      return undefined;
    }
    let active = true;
    getAuthConfig()
      .then((cfg) => {
        if (active && cfg?.google_enabled && cfg?.google_client_id) {
          setGoogleClientId(cfg.google_client_id.trim());
        }
      })
      .catch(() => {
        // Optional runtime Google Sign-In config unavailable.
      });
    return () => {
      active = false;
    };
  }, [googleClientId]);

  useEffect(() => {
    if (!isOpen || !googleClientId || !googleBtnRef.current) {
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
          setError(null);
          setLoading(true);
          try {
            const auth = await googleSignIn({
              credential: response.credential,
              role,
            });
            setSuccessMessage("Signed in with Google. Opening workspace...");
            redirectTimerRef.current = window.setTimeout(() => {
              onAuthenticated(auth);
            }, 220);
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
  }, [isOpen, googleClientId, role, onAuthenticated]);

  if (!isOpen) {
    return null;
  }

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
        mode === "signup" ? "Account created. Opening workspace..." : "Signed in. Opening workspace..."
      );
      redirectTimerRef.current = window.setTimeout(() => {
        onAuthenticated(auth);
      }, 220);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const strengthHint = getPasswordStrengthHint(password);

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-heading"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose?.();
        }
      }}
    >
      <div className="auth-modal-card">
        <div className="panel-header" style={{ marginBottom: "0.9rem" }}>
          <h2 id="auth-modal-heading" className="panel-title">
            Access ConceptTrace
          </h2>
          <button type="button" className="btn" onClick={() => onClose?.()}>
            Close
          </button>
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
          <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.9rem" }}>
            {error}
          </div>
        )}

        {successMessage && (
          <div className="alert-box alert-success" role="status" style={{ marginBottom: "0.9rem" }}>
            {successMessage}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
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
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.3rem" }}>
              <label htmlFor="auth-password" className="cover-form-label" style={{ marginBottom: 0 }}>
                Password
              </label>
              <button
                type="button"
                className="password-toggle-btn"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            <input
              id="auth-password"
              type={showPassword ? "text" : "password"}
              className="input-field cover-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "signup" ? "Create a password (min 8 chars)" : "Enter your password"}
              required
            />
            {mode === "signup" && (
              <div style={{ marginTop: "0.32rem", fontSize: "0.82rem", fontWeight: 600, color: strengthHint.color }}>
                {strengthHint.text}
              </div>
            )}
          </div>

          {mode === "signup" && (
            <div>
              <span className="cover-form-label">Account Role (Optional)</span>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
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

          <button type="submit" className="btn btn-primary" style={{ padding: "0.68rem 1rem", fontSize: "0.95rem" }} disabled={loading}>
            {loading
              ? mode === "signup"
                ? "Creating Account..."
                : "Signing In..."
              : mode === "signup"
                ? "Create Account"
                : "Sign In"}
          </button>
        </form>

        {googleClientId && (
          <div style={{ marginTop: "0.9rem" }}>
            <div ref={googleBtnRef} style={{ display: "flex", justifyContent: "center" }} />
          </div>
        )}

        {showGuestOption && (
          <>
            <div className="cover-divider">
              <span>or</span>
            </div>
            <button
              type="button"
              className="btn"
              style={{ width: "100%", padding: "0.65rem 1rem", fontSize: "0.94rem" }}
              onClick={onGuestEntry}
            >
              Continue as Guest →
            </button>
          </>
        )}
      </div>
    </div>
  );
}
