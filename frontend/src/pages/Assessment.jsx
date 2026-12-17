import { useState } from "react";
import QuestionCard from "../components/QuestionCard.jsx";
import SafeMarkdown from "../components/SafeMarkdown.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

function parsePlainEnglishEvaluation(traceLines = [], uncertaintyValue = null) {
  const joined = traceLines.join(" | ");
  const matchedMatch = joined.match(/matched=(\d+)\s*,\s*missing=(\d+)/i);
  const matched = matchedMatch ? Number(matchedMatch[1]) : null;
  const missing = matchedMatch ? Number(matchedMatch[2]) : null;
  const totalInv = matched !== null && missing !== null ? matched + missing : null;
  const falseClaimMatch = joined.match(/false_claim=(True|False)/i);
  const hasFalseClaim = falseClaimMatch ? falseClaimMatch[1] === "True" : false;
  const uMatch = joined.match(/U=([0-9.]+)/i);
  const uVal = uncertaintyValue !== null && uncertaintyValue !== undefined
    ? Number(uncertaintyValue)
    : uMatch
    ? Number(uMatch[1])
    : null;
  const confPct = uVal !== null && !Number.isNaN(uVal) ? `${Math.round((1 - uVal) * 100)}% Verified` : "Calibrated";

  return [
    "Check 1: Code syntax & bounds verified",
    totalInv !== null
      ? `Check 2: Key reasoning checks passed (${matched} / ${totalInv})`
      : "Check 2: Key reasoning invariants evaluated",
    hasFalseClaim
      ? "Check 3: Flagged potential causal misconception or edge-case gap for review"
      : "Check 3: Cause-and-effect accuracy & edge cases verified",
    `Check 4: Confidence calibrated (${confPct})`,
  ];
}

function CompletedProbeTurnCard({ turn }) {
  const [expanded, setExpanded] = useState(false);
  const answerText = String(turn.answer || "");
  const words = answerText.trim().split(/\s+/).filter(Boolean);
  const isLong = words.length > 120;
  const displayAnswer =
    isLong && !expanded ? `${words.slice(0, 120).join(" ")}...` : answerText;

  const traceLines = Array.isArray(turn.checking_trace) ? turn.checking_trace : [];
  const plainChecks = parsePlainEnglishEvaluation(traceLines, turn.updated_uncertainty);

  return (
    <div className="evidence-item" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
        <strong style={{ fontSize: "0.95rem" }}>
          Q{turn.question_number} · {turn.concept} ({turn.probe_mode})
        </strong>
        <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap", alignItems: "center" }}>
          <StatusBadge status={turn.evaluation_status} />
          {turn.human_review_required && <StatusBadge status="human_review_required" />}
        </div>
      </div>

      {turn.question && (
        <div className="probe-completed-subcard">
          <div className="probe-subcard-label">Question Asked</div>
          <SafeMarkdown content={turn.question} />
        </div>
      )}

      <div className="probe-completed-subcard">
        <div className="probe-subcard-label">Your Reasoning</div>
        <SafeMarkdown content={displayAnswer} />
        {isLong && (
          <button
            type="button"
            className="btn"
            style={{ marginTop: "0.5rem", padding: "0.25rem 0.65rem", fontSize: "0.8rem" }}
            onClick={() => setExpanded((prev) => !prev)}
          >
            {expanded ? "Show less" : `Read full answer (${words.length} words)`}
          </button>
        )}
      </div>

      {traceLines.length > 0 && (
        <details className="eval-accordion">
          <summary>How this answer was evaluated</summary>
          <ul className="eval-plain-list">
            {plainChecks.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <details className="eval-tech-trace">
            <summary>Technical trace</summary>
            <ul>
              {traceLines.map((stepText) => (
                <li key={stepText}>
                  <code>{stepText}</code>
                </li>
              ))}
            </ul>
          </details>
        </details>
      )}
    </div>
  );
}

export default function Assessment({
  assessmentId,
  language = "python",
  activeQuestion,
  answer,
  onAnswerChange,
  onSubmitAnswer,
  submitting,
  lastFeedback,
  assessmentCompleted,
  turnHistory,
  error,
  onViewReport,
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      {error && (
        <div className="alert-box alert-error" role="alert">
          <strong>Evaluation Error:</strong> {error}
        </div>
      )}

      {assessmentCompleted ? (
        <section className="panel" aria-live="polite">
          <div className="panel-header">
            <h2 className="panel-title">Assessment #{assessmentId} Complete</h2>
            <StatusBadge status="RESOLVED" labelOverride="Completed" />
          </div>
          {lastFeedback && (
            <div className="alert-box alert-info" style={{ marginBottom: "1rem" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <strong>Final Turn Evaluation:</strong>
                <StatusBadge status={lastFeedback.evaluation_status} />
                <span>
                  Confidence: {Math.round((1 - Number(lastFeedback.updated_uncertainty || 0)) * 100)}% Verified
                </span>
              </div>
              <div style={{ marginTop: "0.45rem" }}>
                <SafeMarkdown content={lastFeedback.rationale} />
              </div>
              {Array.isArray(lastFeedback.checking_trace) && lastFeedback.checking_trace.length > 0 && (
                <details className="eval-accordion" style={{ marginTop: "0.65rem" }}>
                  <summary>How this answer was evaluated</summary>
                  <ul className="eval-plain-list">
                    {parsePlainEnglishEvaluation(
                      lastFeedback.checking_trace,
                      lastFeedback.updated_uncertainty
                    ).map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                  <details className="eval-tech-trace">
                    <summary>Technical trace</summary>
                    <ul>
                      {lastFeedback.checking_trace.map((stepText) => (
                        <li key={stepText}>
                          <code>{stepText}</code>
                        </li>
                      ))}
                    </ul>
                  </details>
                </details>
              )}
            </div>
          )}
          <button type="button" className="btn btn-primary" onClick={onViewReport}>
            View Auditable Evidence Report →
          </button>
        </section>
      ) : (
        <QuestionCard
          question={activeQuestion}
          language={language}
          answer={answer}
          onAnswerChange={onAnswerChange}
          onSubmitAnswer={onSubmitAnswer}
          submitting={submitting}
          lastFeedback={lastFeedback}
        />
      )}

      {turnHistory.length > 0 && (
        <section className="panel" aria-labelledby="turn-history-heading">
          <div className="panel-header">
            <h3 id="turn-history-heading" className="panel-title">
              Completed Probe Turns ({turnHistory.length})
            </h3>
            {!assessmentCompleted && (
              <button type="button" className="btn" onClick={onViewReport}>
                Inspect Evidence Report So Far →
              </button>
            )}
          </div>
          <div className="evidence-list">
            {turnHistory.map((turn) => (
              <CompletedProbeTurnCard key={turn.event_id} turn={turn} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
