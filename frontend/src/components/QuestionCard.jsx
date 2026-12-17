import { useMemo } from "react";
import { LANGUAGE_MAP } from "../data/languagePresets.js";
import StatusBadge from "./StatusBadge.jsx";

function renderInlineCodePills(text) {
  if (!text) {
    return null;
  }
  const parts = String(text).split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code key={idx} className="inline-code-pill">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function computeChangedLines(originalCode, mutatedCode) {
  const origLines = (originalCode || "").split("\n");
  const mutLines = (mutatedCode || "").split("\n");
  const changed = new Set();
  const maxLen = Math.max(origLines.length, mutLines.length);
  for (let i = 0; i < maxLen; i += 1) {
    if ((origLines[i] ?? "").trim() !== (mutLines[i] ?? "").trim()) {
      changed.add(i);
    }
  }
  return { origLines, mutLines, changed };
}

function LinkedListVisualTrace({ visualTrace }) {
  const nodes = visualTrace?.nodes || ["10", "20", "None"];
  const nullLabel = nodes[2] || "None";
  return (
    <div
      style={{
        border: "1px solid var(--border-subtle)",
        borderRadius: "8px",
        background: "var(--bg-canvas)",
        padding: "0.85rem",
      }}
    >
      <div
        style={{
          fontSize: "0.78rem",
          fontWeight: 700,
          color: "var(--text-secondary)",
          marginBottom: "0.5rem",
        }}
      >
        Visual State Trace: {nodes.join(" -> ")}
      </div>
      <svg
        role="img"
        aria-label={`Linked list trace showing nodes ${nodes.join(" to ")}. Original condition stops temp at node ${nodes[1] || "20"}; modified condition advances temp until ${nullLabel}.`}
        viewBox="0 0 560 155"
        width="100%"
        height="155"
        style={{ display: "block", maxWidth: "560px" }}
      >
        <defs>
          <marker
            id="ll-arrow"
            markerWidth="8"
            markerHeight="8"
            refX="6"
            refY="3"
            orient="auto"
          >
            <path d="M0,0 L0,6 L7,3 z" fill="#9ca3af" />
          </marker>
        </defs>

        <text x="235" y="20" fill="#38bdf8" fontSize="11" fontWeight="700" textAnchor="middle">
          Original stops here (next == {nullLabel})
        </text>
        <path d="M235 26 L235 44" stroke="#38bdf8" strokeWidth="2" />

        <rect x="28" y="48" width="96" height="44" rx="8" fill="#111827" stroke="#374151" strokeWidth="2" />
        <text x="76" y="75" fill="#e5e7eb" fontSize="14" fontWeight="700" textAnchor="middle">
          [{nodes[0] || "10"}]
        </text>

        <line x1="124" y1="70" x2="180" y2="70" stroke="#9ca3af" strokeWidth="2" markerEnd="url(#ll-arrow)" />

        <rect x="186" y="48" width="98" height="44" rx="8" fill="#111827" stroke="#38bdf8" strokeWidth="2" />
        <text x="235" y="75" fill="#e5e7eb" fontSize="14" fontWeight="700" textAnchor="middle">
          [{nodes[1] || "20"}]
        </text>

        <line x1="284" y1="70" x2="342" y2="70" stroke="#9ca3af" strokeWidth="2" markerEnd="url(#ll-arrow)" />

        <rect x="348" y="48" width="96" height="44" rx="8" fill="#111827" stroke="#f59e0b" strokeWidth="2" strokeDasharray="5 3" />
        <text x="396" y="75" fill="#fcd34d" fontSize="14" fontWeight="700" textAnchor="middle">
          {nullLabel}
        </text>

        <path d="M396 96 L396 116" stroke="#f59e0b" strokeWidth="2" />
        <text x="396" y="134" fill="#fcd34d" fontSize="11" fontWeight="700" textAnchor="middle">
          Modified exits here (temp == {nullLabel})
        </text>
      </svg>
    </div>
  );
}

export default function QuestionCard({
  question,
  language = "python",
  answer,
  onAnswerChange,
  onSubmitAnswer,
  submitting,
  lastFeedback,
  maxQuestions = 5,
}) {
  const { origLines, mutLines, changed } = useMemo(
    () => computeChangedLines(question?.original_code, question?.mutated_code),
    [question?.original_code, question?.mutated_code]
  );

  if (!question) {
    return null;
  }

  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;

  return (
    <section className="panel" aria-live="polite" aria-labelledby="active-probe-heading">
      <div className="panel-header">
        <div>
          <span
            style={{
              fontSize: "0.78rem",
              fontWeight: 700,
              color: "var(--accent-blue)",
              textTransform: "uppercase",
              letterSpacing: "0.05em",
            }}
          >
            Question {question.question_number} of {maxQuestions}
          </span>
          <h2 id="active-probe-heading" className="panel-title" style={{ marginTop: "0.15rem" }}>
            Concept: {question.concept}
          </h2>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <StatusBadge status="COUNTERFACTUAL" labelOverride={activeLang.label} />
          <StatusBadge status={question.probe_mode} />
          <span className="badge badge-neutral">
            Type: {question.question_type} · {question.template_id}
          </span>
        </div>
      </div>

      {lastFeedback && (
        <div
          className={`alert-box ${
            lastFeedback.evaluation_status === "demonstrated" ? "alert-info" : "alert-amber"
          }`}
          style={{ marginBottom: "1rem" }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
            <strong>Adaptive Decision:</strong>
            <StatusBadge status={lastFeedback.evaluation_status} />
            <span>
              {question.probe_mode === "FOLLOWUP_TRACE"
                ? `ConceptTrace drilled down on "${question.concept}" via concrete trace follow-up (U=${Number(
                    lastFeedback.updated_uncertainty
                  ).toFixed(2)}).`
                : `ConceptTrace transitioned to "${question.concept}" (${question.probe_mode}) after prior evaluation (U=${Number(
                    lastFeedback.updated_uncertainty
                  ).toFixed(2)}).`}
            </span>
          </div>
          {lastFeedback.rationale && (
            <div style={{ marginTop: "0.35rem", fontSize: "0.82rem", color: "var(--text-secondary)" }}>
              Prior turn rationale: {lastFeedback.rationale}
            </div>
          )}
          {Array.isArray(lastFeedback.checking_trace) && lastFeedback.checking_trace.length > 0 && (
            <ul
              aria-label="Prior turn verification trace"
              style={{
                margin: "0.5rem 0 0",
                paddingLeft: "1.2rem",
                fontSize: "0.78rem",
                color: "var(--text-secondary)",
              }}
            >
              {lastFeedback.checking_trace.map((stepText) => (
                <li key={stepText}>{stepText}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <p style={{ fontSize: "0.98rem", fontWeight: 600, margin: "0 0 1rem", lineHeight: 1.6 }}>
        {renderInlineCodePills(question.question)}
      </p>

      <div className="grid-2" style={{ marginBottom: "1rem" }}>
        <div className="diff-panel">
          <div className="diff-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span>Original Student Code</span>
            <span className="badge badge-neutral">{activeLang.label}</span>
          </div>
          {origLines.map((line, idx) => (
            <div key={`orig-${idx}`} className="diff-line">
              <span className="diff-line-no">{idx + 1}</span>
              <span>{line || " "}</span>
            </div>
          ))}
        </div>

        <div className="diff-panel">
          <div className="diff-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span>
              {question.mutated_code
                ? "Controlled Counterfactual Mutation (AST Diff)"
                : "Target Code Scope (Target lines highlighted for inspection)"}
            </span>
            <span className="badge badge-amber">{activeLang.label} · {activeLang.parserLabel}</span>
          </div>
          {(question.mutated_code ? mutLines : origLines).map((line, idx) => {
            const lineNum = idx + 1;
            const span = question.source_span;
            const isTargetScope =
              !question.mutated_code &&
              span &&
              typeof span.start_line === "number" &&
              typeof span.end_line === "number" &&
              lineNum >= span.start_line &&
              lineNum <= span.end_line;
            return (
              <div
                key={`mut-${idx}`}
                className={`diff-line ${
                  question.mutated_code && changed.has(idx)
                    ? "diff-line-mutated"
                    : isTargetScope
                    ? "diff-line-target"
                    : ""
                }`}
              >
                <span className="diff-line-no">{lineNum}</span>
                <span>{line || " "}</span>
              </div>
            );
          })}
        </div>
      </div>

      {question.visual_trace && (
        <div style={{ marginBottom: "1rem" }}>
          <LinkedListVisualTrace visualTrace={question.visual_trace} />
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSubmitAnswer();
        }}
      >
        <label
          htmlFor="student-answer-input"
          style={{ display: "block", fontWeight: 700, fontSize: "0.88rem", marginBottom: "0.4rem" }}
        >
          Your Causal Prediction / Explanation
        </label>
        <textarea
          id="student-answer-input"
          className="response-textarea"
          value={answer}
          onChange={(e) => onAnswerChange(e.target.value)}
          placeholder="Explain what happens during execution, including pointer termination and edge cases..."
          required
        />
        <div style={{ marginTop: "0.75rem", display: "flex", justifyContent: "flex-end", gap: "0.6rem" }}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={submitting || !answer.trim()}
          >
            {submitting ? "Evaluating Response..." : "Submit Answer"}
          </button>
        </div>
      </form>
    </section>
  );
}
