import QuestionCard from "../components/QuestionCard.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

export default function Assessment({
  assessmentId,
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
                <span>Updated U(c) = {Number(lastFeedback.updated_uncertainty).toFixed(2)}</span>
              </div>
              <p style={{ margin: "0.4rem 0 0", fontSize: "0.85rem" }}>{lastFeedback.rationale}</p>
            </div>
          )}
          <button type="button" className="btn btn-primary" onClick={onViewReport}>
            View Auditable Evidence Report →
          </button>
        </section>
      ) : (
        <QuestionCard
          question={activeQuestion}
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
              <div key={turn.event_id} className="evidence-item">
                <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                  <strong>
                    Q{turn.question_number} · {turn.concept} ({turn.probe_mode})
                  </strong>
                  <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                    <StatusBadge status={turn.evaluation_status} />
                    {turn.human_review_required && (
                      <StatusBadge status="human_review_required" />
                    )}
                  </div>
                </div>
                <p style={{ margin: "0.4rem 0 0", fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                  Answer: &ldquo;{turn.answer}&rdquo;
                </p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
