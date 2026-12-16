import { useCallback, useEffect, useState } from "react";
import BenchmarkModal from "./components/BenchmarkModal.jsx";
import StatusBadge from "./components/StatusBadge.jsx";
import { LANGUAGE_MAP, LANGUAGE_PRESETS } from "./data/languagePresets.js";
import Assessment from "./pages/Assessment.jsx";
import EntryAuthPage from "./pages/EntryAuthPage.jsx";
import Home from "./pages/Home.jsx";
import Report from "./pages/Report.jsx";
import {
  analyzeSubmission,
  checkHealth,
  createSubmission,
  getBenchmark,
  getCurrentUser,
  getReport,
  reviewEvent,
  simulateCode,
  startAssessment,
  submitAnswer,
} from "./services/api.js";

const SESSION_STORAGE_KEY = "concepttrace_session";

function buildInitialCodeMap() {
  return Object.fromEntries(
    LANGUAGE_PRESETS.map((preset) => [preset.id, preset.linkedListCode])
  );
}

function loadStoredSession() {
  try {
    const raw = window.localStorage.getItem(SESSION_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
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
  const [session, setSession] = useState(() => loadStoredSession());
  const [step, setStep] = useState(1);
  const [healthStatus, setHealthStatus] = useState("offline");

  const [language, setLanguage] = useState("python");
  const [codeByLanguage, setCodeByLanguage] = useState(() => buildInitialCodeMap());

  const [studentRef, setStudentRef] = useState(() => {
    const initial = loadStoredSession();
    return initial?.user?.email || initial?.user?.full_name || "demo_student_01";
  });
  const [activePreset, setActivePreset] = useState(null);
  const [presetAnswer, setPresetAnswer] = useState("");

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

  const [simulation, setSimulation] = useState(null);
  const [simLoading, setSimLoading] = useState(false);
  const [simError, setSimError] = useState(null);

  const [benchmarkOpen, setBenchmarkOpen] = useState(false);
  const [benchmarkData, setBenchmarkData] = useState(null);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [benchmarkError, setBenchmarkError] = useState(null);

  const sourceCode = codeByLanguage[language] ?? LANGUAGE_MAP[language]?.linkedListCode ?? "";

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
    setLanguage(nextLang);
    setActivePreset(null);
    setPresetAnswer("");
    setAnalysis(null);
    setAssessmentId(null);
    setActiveQuestion(null);
    setLastFeedback(null);
    setAssessmentCompleted(false);
    setTurnHistory([]);
    setReport(null);
    setSimulation(null);
    setSimError(null);
    setError(null);
  }, []);

  const handleSourceCodeChange = useCallback(
    (newCode) => {
      setCodeByLanguage((prev) => ({ ...prev, [language]: newCode }));
      setActivePreset(null);
      setSimulation(null);
      setSimError(null);
      setError(null);
    },
    [language]
  );

  const handleAuthenticated = useCallback((authResponse) => {
    const nextSession = {
      access_token: authResponse.access_token,
      user: authResponse.user,
      isGuest: false,
    };
    setSession(nextSession);
    saveStoredSession(nextSession);
    setStudentRef(authResponse.user.email || authResponse.user.full_name);
    setStep(1);
    setError(null);
  }, []);

  const handleGuestEntry = useCallback(() => {
    const guestSession = {
      access_token: null,
      user: {
        full_name: "Guest Judge",
        email: "judge_demo@concepttrace.local",
        role: "educator",
        auth_provider: "guest",
        email_verified: false,
      },
      isGuest: true,
    };
    setSession(guestSession);
    saveStoredSession(guestSession);
    setStudentRef("demo_student_01");
    setStep(1);
    setError(null);
  }, []);

  const handleSignOut = useCallback(() => {
    setSession(null);
    saveStoredSession(null);
    setStep(1);
    setAnalysis(null);
    setAssessmentId(null);
    setActiveQuestion(null);
    setLastFeedback(null);
    setAssessmentCompleted(false);
    setTurnHistory([]);
    setReport(null);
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

  const handleSelectPresetAnswer = useCallback((presetKey, answerText) => {
    setActivePreset(presetKey);
    setPresetAnswer(answerText);
    setAnswer(answerText);
  }, []);

  const handleSubmitAndAnalyze = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const sub = await createSubmission({
        student_ref: studentRef.trim(),
        language,
        source_code: sourceCode,
      });
      const analyzed = await analyzeSubmission(sub.id);
      setAnalysis(analyzed);
      setAssessmentId(analyzed.assessment_id);
      setActiveQuestion(null);
      setLastFeedback(null);
      setAssessmentCompleted(false);
      setTurnHistory([]);
      setReport(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [studentRef, language, sourceCode]);

  const handleRunSimulation = useCallback(async () => {
    setSimLoading(true);
    setSimError(null);
    try {
      const simResult = await simulateCode(sourceCode, language);
      setSimulation(simResult);
    } catch (err) {
      setSimError(err.message);
      setSimulation(null);
    } finally {
      setSimLoading(false);
    }
  }, [sourceCode, language]);

  const handleStartProbe = useCallback(async () => {
    if (!assessmentId) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const q1 = await startAssessment(assessmentId);
      setActiveQuestion(q1);
      setAnswer(presetAnswer || "");
      setStep(2);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [assessmentId, presetAnswer]);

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
        setStep(3);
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
          answer,
          evaluation_status: res.evaluation_status,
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
    setStep(1);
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

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            CT
          </div>
          <div>
            <h1 className="brand-title">ConceptTrace Workstation</h1>
            <p className="brand-subtitle">
              Multi-Language AST-Grounded Counterfactual Code Comprehension Assessment
            </p>
          </div>
        </div>

        <div className="topbar-actions">
          <StatusBadge status={healthStatus} />
          <button type="button" className="btn btn-primary" onClick={handleOpenBenchmark}>
            Method A vs. B Benchmark
          </button>

          {isEntered && (
            <>
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.45rem",
                  padding: "0.28rem 0.65rem",
                  borderRadius: "8px",
                  border: "1px solid var(--border-strong)",
                  background: "var(--bg-canvas)",
                  fontSize: "0.82rem",
                }}
              >
                <strong>{session.user.full_name}</strong>
                {session.user.email_verified ? (
                  <StatusBadge status="CONFIRMED" labelOverride="Verified Email" />
                ) : (
                  <StatusBadge
                    status="COUNTERFACTUAL"
                    labelOverride={session.isGuest ? "Guest Demo" : session.user.role}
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

      {isEntered && (
        <nav className="stepper-bar" aria-label="Assessment workflow steps">
          <button
            type="button"
            className="step-pill"
            aria-current={step === 1 ? "step" : undefined}
            onClick={() => setStep(1)}
          >
            1. Submit &amp; AST Inspect
          </button>
          <button
            type="button"
            className="step-pill"
            aria-current={step === 2 ? "step" : undefined}
            disabled={!assessmentId}
            onClick={() => {
              if (activeQuestion || assessmentCompleted) {
                setStep(2);
              } else {
                handleStartProbe();
              }
            }}
          >
            2. Adaptive Counterfactual Probe
          </button>
          <button
            type="button"
            className="step-pill"
            aria-current={step === 3 ? "step" : undefined}
            disabled={!assessmentId}
            onClick={() => loadReport(assessmentId)}
          >
            3. Auditable Evidence Report
          </button>
        </nav>
      )}

      <main className="main-container">
        {!isEntered ? (
          <EntryAuthPage
            onAuthenticated={handleAuthenticated}
            onGuestEntry={handleGuestEntry}
          />
        ) : (
          <>
            {step === 1 && (
              <Home
                language={language}
                onLanguageChange={handleLanguageChange}
                studentRef={studentRef}
                onStudentRefChange={setStudentRef}
                sourceCode={sourceCode}
                onSourceCodeChange={handleSourceCodeChange}
                onSelectPresetAnswer={handleSelectPresetAnswer}
                activePreset={activePreset}
                analysis={analysis}
                loading={loading}
                error={error}
                onSubmitAndAnalyze={handleSubmitAndAnalyze}
                onStartProbe={handleStartProbe}
                simulation={simulation}
                simLoading={simLoading}
                simError={simError}
                onRunSimulation={handleRunSimulation}
              />
            )}

            {step === 2 && (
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

            {step === 3 && (
              <Report
                report={report}
                loading={loading}
                error={error}
                onRefresh={() => loadReport(assessmentId)}
                onReviewEvent={handleReviewEvent}
                reviewingEventId={reviewingEventId}
                onBackToStart={handleReset}
              />
            )}
          </>
        )}
      </main>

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
