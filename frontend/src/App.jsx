import { useCallback, useEffect, useState } from "react";
import BenchmarkModal from "./components/BenchmarkModal.jsx";
import { LINKED_LIST_SAMPLE_CODE } from "./components/CodeEditor.jsx";
import StatusBadge from "./components/StatusBadge.jsx";
import Assessment from "./pages/Assessment.jsx";
import Home from "./pages/Home.jsx";
import Report from "./pages/Report.jsx";
import {
  analyzeSubmission,
  checkHealth,
  createSubmission,
  getBenchmark,
  getReport,
  reviewEvent,
  startAssessment,
  submitAnswer,
} from "./services/api.js";

export default function App() {
  const [step, setStep] = useState(1);
  const [healthStatus, setHealthStatus] = useState("offline");

  const [studentRef, setStudentRef] = useState("demo_student_01");
  const [sourceCode, setSourceCode] = useState(LINKED_LIST_SAMPLE_CODE);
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

  const [benchmarkOpen, setBenchmarkOpen] = useState(false);
  const [benchmarkData, setBenchmarkData] = useState(null);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [benchmarkError, setBenchmarkError] = useState(null);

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
        language: "python",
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
  }, [studentRef, sourceCode]);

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
              AST-Grounded Counterfactual Code Comprehension Assessment
            </p>
          </div>
        </div>

        <div className="topbar-actions">
          <StatusBadge status={healthStatus} />
          <button type="button" className="btn btn-primary" onClick={handleOpenBenchmark}>
            Method A vs. B Benchmark
          </button>
        </div>
      </header>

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

      <main className="main-container">
        {step === 1 && (
          <Home
            studentRef={studentRef}
            onStudentRefChange={setStudentRef}
            sourceCode={sourceCode}
            onSourceCodeChange={(val) => {
              setSourceCode(val);
              setActivePreset(null);
            }}
            onSelectPresetAnswer={handleSelectPresetAnswer}
            activePreset={activePreset}
            analysis={analysis}
            loading={loading}
            error={error}
            onSubmitAndAnalyze={handleSubmitAndAnalyze}
            onStartProbe={handleStartProbe}
          />
        )}

        {step === 2 && (
          <Assessment
            assessmentId={assessmentId}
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
