import { useCallback, useEffect, useState } from "react";
import BenchmarkModal from "./components/BenchmarkModal.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import ExecutionSimulator from "./components/ExecutionSimulator.jsx";
import StatusBadge from "./components/StatusBadge.jsx";
import { LANGUAGE_MAP } from "./data/languagePresets.js";
import Assessment from "./pages/Assessment.jsx";
import EntryAuthPage from "./pages/EntryAuthPage.jsx";
import Home from "./pages/Home.jsx";
import Report from "./pages/Report.jsx";
import {
  analyzeSubmission,
  checkHealth,
  createSubmission,
  diagnoseCode,
  getBenchmark,
  getCurrentUser,
  getReport,
  optimizeCode,
  reviewEvent,
  simulateCode,
  startAssessment,
  submitAnswer,
} from "./services/api.js";

const SESSION_STORAGE_KEY = "concepttrace_session";

function loadStoredSession() {
  try {
    const raw = window.localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || !parsed.user || typeof parsed.user !== "object") {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function saveStoredSession(session) {
  try {
    if (!session) {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
    } else {
      window.localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    }
  } catch {
    // Ignore storage quota errors in restricted browser contexts.
  }
}

export default function App() {
  const [theme, setTheme] = useState(
    () => document.documentElement.getAttribute("data-theme") || "dark"
  );
  const [session, setSession] = useState(() => loadStoredSession());
  const [activeView, setActiveView] = useState("studio");
  const [healthStatus, setHealthStatus] = useState("offline");

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        window.localStorage.setItem("concepttrace_theme", next);
      } catch {
        // Ignore storage errors.
      }
      return next;
    });
  }, []);

  const [language, setLanguage] = useState("python");
  // Blank-first workspace: never pre-fill sample code or overwrite user code on language switches.
  const [sourceCode, setSourceCode] = useState("");

  const [studentRef, setStudentRef] = useState(() => {
    const initial = loadStoredSession();
    return initial?.user?.email || initial?.user?.full_name || "guest@concepttrace.app";
  });

  const [diagnostics, setDiagnostics] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [assessmentId, setAssessmentId] = useState(null);
  const [activeQuestion, setActiveQuestion] = useState(null);
  const [answer, setAnswer] = useState("");
  const [lastFeedback, setLastFeedback] = useState(null);
  const [assessmentCompleted, setAssessmentCompleted] = useState(false);
  const [turnHistory, setTurnHistory] = useState([]);

  const [report, setReport] = useState(null);
  const [reviewingEventId, setReviewingEventId] = useState(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const [stdinInput, setStdinInput] = useState("");
  const [submissionSimSummary, setSubmissionSimSummary] = useState(null);
  const [complexityData, setComplexityData] = useState(null);
  const [simulation, setSimulation] = useState(null);
  const [simLoading, setSimLoading] = useState(false);
  const [simError, setSimError] = useState(null);

  const [benchmarkOpen, setBenchmarkOpen] = useState(false);
  const [benchmarkData, setBenchmarkData] = useState(null);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [benchmarkError, setBenchmarkError] = useState(null);
  const [authTabRequest, setAuthTabRequest] = useState({ mode: "signin", seq: 0 });

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((res) => {
        if (active && res?.status === "ok") {
          setHealthStatus("ok");
        }
      })
      .catch(() => {
        if (active) {
          setHealthStatus("offline");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!session?.access_token || session?.isGuest) {
      return undefined;
    }
    let active = true;
    getCurrentUser(session.access_token)
      .then((user) => {
        if (!active) {
          return;
        }
        const updated = { ...session, user };
        setSession(updated);
        saveStoredSession(updated);
      })
      .catch(() => {
        if (active) {
          setSession(null);
          saveStoredSession(null);
        }
      });
    return () => {
      active = false;
    };
    // Verify persisted token once on initial mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleLanguageChange = useCallback((nextLang) => {
    // Preserve typed/pasted sourceCode when switching languages.
    setLanguage(nextLang);
    setDiagnostics(null);
    setAnalysis(null);
    setAssessmentId(null);
    setActiveQuestion(null);
    setLastFeedback(null);
    setAssessmentCompleted(false);
    setTurnHistory([]);
    setReport(null);
    setSubmissionSimSummary(null);
    setComplexityData(null);
    setSimulation(null);
    setSimError(null);
    setError(null);
  }, []);

  const handleSourceCodeChange = useCallback((newCode) => {
    setSourceCode(newCode);
    setDiagnostics(null);
    setSubmissionSimSummary(null);
    setComplexityData(null);
    setSimulation(null);
    setSimError(null);
    setError(null);
  }, []);

  const handleAuthenticated = useCallback((authResponse) => {
    const nextSession = {
      access_token: authResponse.access_token,
      user: authResponse.user,
      isGuest: false,
    };
    setSession(nextSession);
    saveStoredSession(nextSession);
    setStudentRef(authResponse.user.email || authResponse.user.full_name);
    setActiveView("studio");
    setError(null);
  }, []);

  const handleGuestEntry = useCallback(() => {
    const guestSession = {
      access_token: null,
      user: {
        full_name: "Guest Developer",
        email: "guest@concepttrace.app",
        role: "student",
        auth_provider: "guest",
        email_verified: false,
      },
      isGuest: true,
    };
    setSession(guestSession);
    saveStoredSession(guestSession);
    setStudentRef("guest@concepttrace.app");
    setActiveView("studio");
    setError(null);
  }, []);

  const handleSignOut = useCallback(() => {
    setSession(null);
    saveStoredSession(null);
    setActiveView("studio");
    setDiagnostics(null);
    setAnalysis(null);
    setAssessmentId(null);
    setActiveQuestion(null);
    setLastFeedback(null);
    setAssessmentCompleted(false);
    setTurnHistory([]);
    setReport(null);
    setSubmissionSimSummary(null);
    setComplexityData(null);
    setSimulation(null);
    setError(null);
  }, []);

  const handleOpenBenchmark = useCallback(async () => {
    setBenchmarkOpen(true);
    setBenchmarkLoading(true);
    setBenchmarkError(null);
    try {
      const data = await getBenchmark();
      setBenchmarkData(data);
    } catch (err) {
      setBenchmarkError(err.message);
    } finally {
      setBenchmarkLoading(false);
    }
  }, []);

  const handleCheckAndAnalyze = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const diag = await diagnoseCode(sourceCode, language);
      setDiagnostics(diag);

      if (!diag.is_valid) {
        setAnalysis(null);
        setAssessmentId(null);
        return;
      }

      const sub = await createSubmission({
        student_ref: studentRef.trim(),
        language,
        source_code: sourceCode,
        stdin_input: stdinInput,
      });
      if (sub.simulation_summary) {
        setSubmissionSimSummary(sub.simulation_summary);
      }
      if (sub.complexity_and_optimization) {
        setComplexityData(sub.complexity_and_optimization);
      }
      const analyzed = await analyzeSubmission(sub.id);
      setAnalysis(analyzed);
      setAssessmentId(analyzed.assessment_id);
      setActiveQuestion(null);
      setLastFeedback(null);
      setAssessmentCompleted(false);
      setTurnHistory([]);
      setReport(null);
    } catch (err) {
      if (err.detail?.diagnostics) {
        setDiagnostics(err.detail.diagnostics);
      } else {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, [studentRef, language, sourceCode, stdinInput]);

  const handleRunSimulation = useCallback(
    async (switchToSimulatorView = false, stdinOverride = undefined) => {
      if (!sourceCode.trim()) {
        setSimError("Please write or paste code before running the Step Simulator.");
        return;
      }
      const effectiveStdin = stdinOverride !== undefined ? stdinOverride : stdinInput;
      setSimLoading(true);
      setSimError(null);
      try {
        const [simResult, optResult] = await Promise.all([
          simulateCode(sourceCode, language, effectiveStdin),
          optimizeCode(sourceCode, language, effectiveStdin).catch(() => null),
        ]);
        setSimulation(simResult);
        if (optResult) {
          setComplexityData(optResult);
        }
        if (simResult.diagnostics) {
          setDiagnostics(simResult.diagnostics);
        }
        if (switchToSimulatorView) {
          setActiveView("simulator");
        }
      } catch (err) {
        setSimError(err.message);
        if (err.detail?.diagnostics) {
          setDiagnostics(err.detail.diagnostics);
        }
        setSimulation(null);
      } finally {
        setSimLoading(false);
      }
    },
    [sourceCode, language, stdinInput]
  );

  const handleStartProbe = useCallback(async () => {
    if (!assessmentId) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const q1 = await startAssessment(assessmentId);
      setActiveQuestion(q1);
      setAnswer("");
      setActiveView("probe");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [assessmentId]);

  const loadReport = useCallback(
    async (targetAssessmentId = assessmentId) => {
      if (!targetAssessmentId) {
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const rep = await getReport(targetAssessmentId);
        setReport(rep);
        setActiveView("report");
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [assessmentId]
  );

  const handleSubmitAnswer = useCallback(async () => {
    if (!assessmentId || !activeQuestion) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await submitAnswer(assessmentId, {
        event_id: activeQuestion.event_id,
        answer,
      });

      setTurnHistory((prev) => [
        ...prev,
        {
          event_id: activeQuestion.event_id,
          question_number: activeQuestion.question_number,
          concept: activeQuestion.concept,
          probe_mode: activeQuestion.probe_mode,
          question: activeQuestion.question,
          answer,
          evaluation_status: res.evaluation_status,
          updated_uncertainty: res.updated_uncertainty,
          human_review_required: res.human_review_required,
          checking_trace: res.checking_trace || [],
        },
      ]);
      setLastFeedback(res);
      setAnswer("");

      if (res.assessment_completed || !res.next_question) {
        setAssessmentCompleted(true);
        setActiveQuestion(null);
      } else {
        setActiveQuestion(res.next_question);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [assessmentId, activeQuestion, answer]);

  const handleReviewEvent = useCallback(
    async (eventId, statusValue) => {
      setReviewingEventId(eventId);
      setError(null);
      try {
        await reviewEvent(eventId, statusValue);
        if (assessmentId) {
          const refreshed = await getReport(assessmentId);
          setReport(refreshed);
        }
      } catch (err) {
        setError(err.message);
      } finally {
        setReviewingEventId(null);
      }
    },
    [assessmentId]
  );

  const handleReset = useCallback(() => {
    setActiveView("studio");
    setDiagnostics(null);
    setAnalysis(null);
    setAssessmentId(null);
    setActiveQuestion(null);
    setLastFeedback(null);
    setAssessmentCompleted(false);
    setTurnHistory([]);
    setReport(null);
    setError(null);
  }, []);

  const isEntered = Boolean(session?.user);

  const handleNavigateToAuth = useCallback((targetMode) => {
    setAuthTabRequest((prev) => ({ mode: targetMode, seq: prev.seq + 1 }));
    const authEl = document.getElementById("auth-panel");
    if (authEl) {
      authEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            CT
          </div>
          <div>
            <h1 className="brand-title">ConceptTrace</h1>
            {isEntered && (
              <p className="brand-subtitle">
                Code Diagnostics · Visual Execution Simulator · Auditable Logic Proof
              </p>
            )}
          </div>
        </div>

        {!isEntered && (
          <nav className="landing-nav" aria-label="Page sections">
            <a href="#what" className="landing-nav-link">
              Overview
            </a>
            <a href="#how-it-works" className="landing-nav-link">
              How It Works
            </a>
            <a href="#functions" className="landing-nav-link">
              Outcomes
            </a>
            <a href="#languages" className="landing-nav-link">
              Languages
            </a>
          </nav>
        )}

        <div className="topbar-actions">
          <StatusBadge status={healthStatus} />

          <button
            type="button"
            className="btn theme-toggle-btn"
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            aria-pressed={theme === "light"}
            onClick={handleToggleTheme}
          >
            {theme === "dark" ? (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
              </svg>
            ) : (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
              </svg>
            )}
            <span>{theme === "dark" ? "Light" : "Dark"}</span>
          </button>

          {!isEntered ? (
            <>
              <button
                type="button"
                className="btn"
                onClick={() => handleNavigateToAuth("signin")}
              >
                Sign In
              </button>
              <button
                type="button"
                className="btn btn-primary btn-pill"
                onClick={() => handleNavigateToAuth("signup")}
              >
                Create Free Account →
              </button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn-primary" onClick={handleOpenBenchmark}>
                Benchmark
              </button>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.45rem",
                  padding: "0.28rem 0.65rem",
                  borderRadius: "8px",
                  border: "1px solid var(--border-strong)",
                  background: "var(--bg-canvas)",
                  fontSize: "0.84rem",
                }}
              >
                <strong>{session.user.full_name}</strong>
                {session.user.email_verified ? (
                  <StatusBadge status="CONFIRMED" labelOverride="Verified" />
                ) : (
                  <StatusBadge
                    status="COUNTERFACTUAL"
                    labelOverride={session.isGuest ? "Guest" : session.user.role}
                  />
                )}
              </div>
              <button type="button" className="btn" onClick={handleSignOut}>
                Sign Out
              </button>
            </>
          )}
        </div>
      </header>

      {!isEntered ? (
        <main className="main-container">
          <EntryAuthPage
            authTabRequest={authTabRequest}
            onRequestAuthTab={handleNavigateToAuth}
            onAuthenticated={handleAuthenticated}
            onGuestEntry={handleGuestEntry}
          />
        </main>
      ) : (
        <div className="workspace-layout">
          <aside className="workspace-sidebar" aria-label="Workspace Navigation">
            <div className="sidebar-kicker">CONCEPTTRACE • WORKSPACE</div>
            <nav className="sidebar-nav">
              <button
                type="button"
                className="sidebar-nav-item"
                aria-current={activeView === "studio" ? "page" : undefined}
                onClick={() => setActiveView("studio")}
              >
                <span>Code Analyzer</span>
                <span style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                  {LANGUAGE_MAP[language]?.label}
                </span>
              </button>

              <button
                type="button"
                className="sidebar-nav-item"
                aria-current={activeView === "simulator" ? "page" : undefined}
                onClick={() => {
                  setActiveView("simulator");
                  if (!simulation && sourceCode.trim()) {
                    handleRunSimulation(false);
                  }
                }}
              >
                <span>Step Simulator</span>
                {simulation?.total_steps ? (
                  <span style={{ fontSize: "0.72rem", color: "var(--accent-blue)" }}>
                    {simulation.total_steps} steps
                  </span>
                ) : null}
              </button>

              <button
                type="button"
                className="sidebar-nav-item"
                aria-current={activeView === "probe" ? "page" : undefined}
                disabled={!assessmentId}
                onClick={() => {
                  if (activeQuestion || assessmentCompleted) {
                    setActiveView("probe");
                  } else {
                    handleStartProbe();
                  }
                }}
              >
                <span>Logic Probe</span>
              </button>

              <button
                type="button"
                className="sidebar-nav-item"
                aria-current={activeView === "report" ? "page" : undefined}
                disabled={!assessmentId}
                onClick={() => loadReport(assessmentId)}
              >
                <span>Evidence Report</span>
              </button>

              <button
                type="button"
                className="sidebar-nav-item"
                aria-current={benchmarkOpen ? "page" : undefined}
                onClick={handleOpenBenchmark}
              >
                <span>Benchmark</span>
                <span style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>A vs B</span>
              </button>
            </nav>
          </aside>

          <main className="main-container">
            {activeView === "studio" && (
              <Home
                language={language}
                onLanguageChange={handleLanguageChange}
                studentRef={studentRef}
                onStudentRefChange={setStudentRef}
                sourceCode={sourceCode}
                onSourceCodeChange={handleSourceCodeChange}
                stdinInput={stdinInput}
                onStdinInputChange={setStdinInput}
                diagnostics={diagnostics}
                analysis={analysis}
                loading={loading}
                error={error}
                onCheckAndAnalyze={handleCheckAndAnalyze}
                onOpenSimulator={() => handleRunSimulation(true)}
                onStartProbe={handleStartProbe}
                simulation={simulation}
                simulationSummary={simulation || submissionSimSummary}
                complexityData={complexityData}
                simLoading={simLoading}
                simError={simError}
                onRunSimulation={(stdinOverride) => handleRunSimulation(false, stdinOverride)}
              />
            )}

            {activeView === "simulator" && (
              <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "0.75rem",
                  }}
                >
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setActiveView("studio")}
                  >
                    ← Back to Code Studio
                  </button>
                </div>

                {simError && (
                  <div className="alert-box alert-error" role="alert">
                    <strong>Simulator Error:</strong> {simError}
                  </div>
                )}

                <ErrorBoundary
                  componentName="Step Simulator"
                  onReset={() => {
                    setSimulation(null);
                    setSimError(null);
                  }}
                >
                  <ExecutionSimulator
                    sourceCode={sourceCode}
                    language={language}
                    stdinInput={stdinInput}
                    onStdinInputChange={setStdinInput}
                    onSourceCodeChange={handleSourceCodeChange}
                    onLanguageChange={handleLanguageChange}
                    onRunSimulation={(stdinOverride) => handleRunSimulation(false, stdinOverride)}
                    simLoading={simLoading}
                    simulation={simulation}
                    issues={diagnostics?.whats_wrong || []}
                    evidence={analysis?.evidence || []}
                  />
                </ErrorBoundary>
              </div>
            )}

            {activeView === "probe" && (
              <Assessment
                assessmentId={assessmentId}
                language={language}
                activeQuestion={activeQuestion}
                answer={answer}
                onAnswerChange={setAnswer}
                onSubmitAnswer={handleSubmitAnswer}
                submitting={loading}
                lastFeedback={lastFeedback}
                assessmentCompleted={assessmentCompleted}
                turnHistory={turnHistory}
                error={error}
                onViewReport={() => loadReport(assessmentId)}
              />
            )}

            {activeView === "report" && (
              <Report
                report={report}
                loading={loading}
                error={error}
                onRefresh={() => loadReport(assessmentId)}
                onReviewEvent={handleReviewEvent}
                reviewingEventId={reviewingEventId}
                onBackToStart={handleReset}
                onJumpToProbe={() => {
                  if (activeQuestion || assessmentCompleted) {
                    setActiveView("probe");
                  } else {
                    handleStartProbe();
                  }
                }}
                onJumpToAnalyzer={() => setActiveView("studio")}
              />
            )}
          </main>
        </div>
      )}

      <BenchmarkModal
        isOpen={benchmarkOpen}
        onClose={() => setBenchmarkOpen(false)}
        benchmark={benchmarkData}
        loading={benchmarkLoading}
        error={benchmarkError}
      />
    </div>
  );
}
