import { useState } from "react";
import CodeEditor from "../components/CodeEditor.jsx";
import ErrorBoundary from "../components/ErrorBoundary.jsx";
import ExecutionSimulator, { CodeStructureSummary } from "../components/ExecutionSimulator.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { LANGUAGE_MAP } from "../data/languagePresets.js";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";

function cleanPlainText(text) {
  return typeof text === "string" ? text.replace(/\*\*/g, "") : text;
}

function HighlightedSnippet({ code, language = "python" }) {
  const lines = String(code || "").split("\n");
  const tokenLines = tokenizeCodeLines(code || "", language);

  return (
    <div className="proof-code-box">
      {lines.map((line, idx) => {
        const lineTokens = tokenLines[idx] || [];
        return (
          <div key={idx} className="proof-code-line">
            <span className="proof-code-lineno">{idx + 1}</span>
            <span className="proof-code-content">
              {lineTokens.length > 0
                ? lineTokens.map((tok, tIdx) => (
                    <span key={tIdx} className={`tok-${tok.type}`}>
                      {tok.text}
                    </span>
                  ))
                : line || " "}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function ComplexityOptimizationPanel({ complexityData, sourceCode, language }) {
  const [showCompare, setShowCompare] = useState(false);
  const [copiedOpt, setCopiedOpt] = useState(false);

  if (!complexityData) {
    return null;
  }

  const orig = complexityData.original_complexity || {};
  const opt = complexityData.optimized_suggestion || {};
  const signals = Array.isArray(complexityData.topic_signals) ? complexityData.topic_signals : [];

  const handleCopyOptimized = async () => {
    if (!opt.optimized_code) {
      return;
    }
    try {
      await navigator.clipboard?.writeText(opt.optimized_code);
      setCopiedOpt(true);
      window.setTimeout(() => setCopiedOpt(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div className="evidence-item" style={{ marginTop: "1rem" }} aria-label="Topic, Complexity, and Optimization">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.5rem",
          marginBottom: "0.65rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <strong style={{ fontSize: "0.95rem" }}>Complexity &amp; Optimization</strong>
          {complexityData.detected_topic && (
            <StatusBadge status="COUNTERFACTUAL" labelOverride={complexityData.detected_topic} />
          )}
        </div>
        {opt.available && (
          <StatusBadge
            status={opt.output_verified ? "CONFIRMED" : "COUNTERFACTUAL"}
            labelOverride={opt.output_verified ? "Output Verified" : "Static Parse Verified"}
          />
        )}
      </div>

      {signals.length > 0 && (
        <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginBottom: "0.6rem" }}>
          Signals: {signals.join(" · ")}
        </div>
      )}

      <div className="grid-2" style={{ gap: "0.75rem" }}>
        <div
          style={{
            padding: "0.65rem 0.75rem",
            borderRadius: "8px",
            background: "var(--bg-panel-alt)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.76rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase" }}>
            Original Complexity (Static Estimate)
          </div>
          <div style={{ fontSize: "0.96rem", fontWeight: 700, marginTop: "0.25rem", fontFamily: "var(--font-mono)" }}>
            Time: {orig.time || "N/A"} · Space: {orig.space || "N/A"}
          </div>
          <p style={{ margin: "0.3rem 0 0", fontSize: "0.82rem", color: "var(--text-secondary)" }}>
            {orig.reason || ""}
          </p>
        </div>

        <div
          style={{
            padding: "0.65rem 0.75rem",
            borderRadius: "8px",
            background: "var(--bg-panel-alt)",
            border: opt.available ? "1px solid var(--accent-green)" : "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.76rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase" }}>
            {opt.available ? `Suggested: ${opt.title}` : "Optimization Status"}
          </div>
          <div style={{ fontSize: "0.96rem", fontWeight: 700, marginTop: "0.25rem", fontFamily: "var(--font-mono)", color: opt.available ? "var(--accent-green)" : "var(--text-primary)" }}>
            Time: {opt.time || orig.time || "N/A"} · Space: {opt.space || orig.space || "N/A"}
          </div>
          <p style={{ margin: "0.3rem 0 0", fontSize: "0.82rem", color: "var(--text-secondary)" }}>
            {opt.explanation || "Already well-structured — no major asymptotic speedup detected."}
          </p>
        </div>
      </div>

      {opt.available && opt.optimized_code && (
        <div style={{ marginTop: "0.75rem" }}>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              className={`btn ${showCompare ? "btn-primary" : ""}`}
              onClick={() => setShowCompare((prev) => !prev)}
            >
              {showCompare ? "Hide Original vs. Optimized" : "Compare Original vs. Optimized"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={handleCopyOptimized}
            >
              {copiedOpt ? "Copied Optimized Code" : "Copy Optimized Code"}
            </button>
          </div>

          {showCompare && (
            <div className="grid-2" style={{ marginTop: "0.75rem", gap: "0.75rem" }}>
              <div>
                <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-muted)", marginBottom: "0.3rem" }}>
                  Original Code ({orig.time} / {orig.space})
                </div>
                <HighlightedSnippet code={sourceCode} language={language} />
              </div>
              <div>
                <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--accent-green)", marginBottom: "0.3rem" }}>
                  Optimized Suggestion ({opt.time} / {opt.space})
                </div>
                <HighlightedSnippet code={opt.optimized_code} language={language} />
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ProgramOutputPanel({ diagnostics, simulationSummary, complexityData, stdinInput }) {
  const [copied, setCopied] = useState(false);

  const hasIssues = diagnostics && !diagnostics.is_valid;
  const needsInputNotice =
    !hasIssues &&
    Boolean(simulationSummary?.needs_input) &&
    !(stdinInput || "").trim();
  const promptList = (simulationSummary?.input_prompts || []).join(", ") || "program values";
  const hasOutput =
    simulationSummary &&
    simulationSummary.final_output !== undefined &&
    simulationSummary.final_output !== null &&
    simulationSummary.final_output !== "";

  let bodyText = "Run Check & Analyze Code or Run & Visualize Process to view output.";
  let textColor = "var(--text-muted)";
  let badgeStatus = "COUNTERFACTUAL";
  let badgeLabel = "Idle";

  if (hasIssues) {
    bodyText = "Fix syntax errors above to view output";
    textColor = "#fca5a5";
    badgeStatus = "FAIL";
    badgeLabel = "Issues Found";
  } else if (simulationSummary) {
    badgeStatus = "CONFIRMED";
    badgeLabel = "Exit 0 · Static Trace";
    if (hasOutput) {
      bodyText = simulationSummary.final_output;
      textColor = "#86efac";
    } else {
      bodyText = "No console output produced";
      textColor = "var(--text-secondary)";
    }
  }

  const handleCopyOutput = async () => {
    if (!hasOutput) {
      return;
    }
    try {
      await navigator.clipboard?.writeText(simulationSummary.final_output);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="evidence-item"
      style={{ marginTop: "1rem" }}
      aria-label="Program Output Console"
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.5rem",
          marginBottom: "0.55rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <strong style={{ fontSize: "0.95rem" }}>Program Output (stdout)</strong>
          {complexityData?.detected_topic && (
            <StatusBadge status="COUNTERFACTUAL" labelOverride={complexityData.detected_topic} />
          )}
        </div>
        <div style={{ display: "flex", gap: "0.45rem", alignItems: "center" }}>
          <StatusBadge status={badgeStatus} labelOverride={badgeLabel} />
          <button
            type="button"
            className="btn"
            style={{ padding: "0.28rem 0.65rem", fontSize: "0.8rem" }}
            disabled={!hasOutput || hasIssues}
            onClick={handleCopyOutput}
          >
            {copied ? "Copied" : "Copy Output"}
          </button>
        </div>
      </div>

      {needsInputNotice && (
        <div
          className="alert-box alert-amber"
          role="status"
          style={{ marginBottom: "0.65rem", fontSize: "0.86rem" }}
        >
          This program waits for input ({promptList}). Enter values like <code>5 7</code> in{" "}
          <strong>Program Input (stdin)</strong> and click <strong>Check &amp; Analyze Code</strong>{" "}
          or <strong>Run &amp; Visualize Process</strong> to compute the exact output.
        </div>
      )}

      <pre
        className="stdout-terminal"
        style={{ color: textColor, fontSize: "0.92rem", lineHeight: 1.65 }}
        aria-live="polite"
      >
        {bodyText}
      </pre>
      {simulationSummary && !hasIssues && (
        <div style={{ marginTop: "0.4rem", fontSize: "0.8rem", color: "var(--text-muted)" }}>
          Static trace steps: {simulationSummary.total_steps ?? 0}
        </div>
      )}
    </div>
  );
}

function DiagnosticReportPanel({
  diagnostics,
  analysis,
  onOpenSimulator,
  onStartProbe,
  loading,
}) {
  if (!diagnostics) {
    return (
      <div className="alert-box alert-info">
        Write or paste your code on the left, select the language, and click{" "}
        <strong>Check &amp; Analyze Code</strong> to see a full breakdown of what is right,
        what needs fixing, and its structural summary.
      </div>
    );
  }

  const isValid = Boolean(diagnostics.is_valid);
  const whatsRight = diagnostics.whats_right || [];
  const whatsWrong = diagnostics.whats_wrong || [];
  const structure = diagnostics.structure_summary;

  return (
    <div
      style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}
      aria-live="polite"
      aria-label="Code Diagnostic Report"
    >
      <div
        className={`alert-box ${isValid ? "alert-info" : "alert-error"}`}
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.6rem",
        }}
      >
        <div>
          <strong style={{ fontSize: "1rem" }}>
            Code Diagnostic Report (What&apos;s Right &amp; What&apos;s Wrong)
          </strong>
          {structure?.plain_english_summary && (
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.9rem", color: "var(--text-secondary)" }}>
              {cleanPlainText(structure.plain_english_summary)}
            </p>
          )}
        </div>
        <StatusBadge
          status={isValid ? "CONFIRMED" : "FAIL"}
          labelOverride={diagnostics.status_label}
        />
      </div>

      {whatsWrong.length > 0 && (
        <div
          className="evidence-item"
          style={{ borderColor: "var(--accent-red)", background: "rgba(239, 68, 68, 0.08)" }}
        >
          <strong style={{ fontSize: "0.94rem", color: "var(--accent-red)" }}>
            Issues Found ({whatsWrong.length})
          </strong>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem", marginTop: "0.55rem" }}>
            {whatsWrong.map((issue, idx) => (
              <div
                key={`${issue.category}-${idx}`}
                style={{
                  padding: "0.6rem 0.75rem",
                  borderRadius: "7px",
                  border: "1px solid var(--border-strong)",
                  background: "var(--bg-canvas)",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.45rem" }}>
                  <strong>
                    {issue.line ? `Line ${issue.line} · ` : ""}
                    {issue.category}
                  </strong>
                  <StatusBadge
                    status={issue?.severity === "error" ? "FAIL" : "FOLLOWUP_REQUIRED"}
                    labelOverride={String(issue?.severity || "warning").toUpperCase()}
                  />
                </div>
                <p style={{ margin: "0.3rem 0 0.25rem", fontSize: "0.9rem", color: "var(--text-primary)" }}>
                  {String(issue?.message ?? "")}
                </p>
                <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--accent-amber)", fontWeight: 600 }}>
                  <strong>Fix hint:</strong> {String(issue?.fix_hint ?? "")}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {whatsRight.length > 0 && (
        <div
          className="evidence-item"
          style={{ borderColor: "var(--accent-green)", background: "rgba(16, 185, 129, 0.07)" }}
        >
          <strong style={{ fontSize: "0.94rem", color: "var(--accent-green)" }}>
            Verified Checks ({whatsRight.length})
          </strong>
          <ul style={{ margin: "0.45rem 0 0", paddingLeft: "1.25rem", fontSize: "0.9rem" }}>
            {whatsRight.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {structure && <CodeStructureSummary report={structure} />}

      <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-primary"
          disabled={!isValid || loading}
          onClick={onOpenSimulator}
        >
          Open in Step Simulator →
        </button>

        {analysis && (
          <button
            type="button"
            className="btn btn-green"
            disabled={!isValid || loading || analysis.detected_concepts.length === 0}
            onClick={onStartProbe}
          >
            Start Logic Probe →
          </button>
        )}
      </div>
    </div>
  );
}

export default function Home({
  language,
  onLanguageChange,
  studentRef,
  onStudentRefChange,
  sourceCode,
  onSourceCodeChange,
  stdinInput = "",
  onStdinInputChange,
  diagnostics,
  analysis,
  loading,
  error,
  onCheckAndAnalyze,
  onOpenSimulator,
  onStartProbe,
  simulation,
  simulationSummary,
  complexityData,
  simLoading,
  simError,
  onRunSimulation,
}) {
  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      {error && (
        <div className="alert-box alert-error" role="alert">
          <strong>Submission / AST Error:</strong> {error}
        </div>
      )}

      <div className="grid-home">
        <CodeEditor
          language={language}
          onLanguageChange={onLanguageChange}
          sourceCode={sourceCode}
          onChange={onSourceCodeChange}
          evidence={analysis?.evidence || []}
          issues={diagnostics?.whats_wrong || []}
        />

        <section className="panel" aria-labelledby="ast-inspector-heading">
          <div className="panel-header">
            <h2 id="ast-inspector-heading" className="panel-title">
              1. Check &amp; Analyze Code ({activeLang.label})
            </h2>
            {analysis && (
              <StatusBadge
                status="CONFIRMED"
                labelOverride={`Assessment #${analysis.assessment_id}`}
              />
            )}
          </div>

          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: "0.75rem",
              marginBottom: "1rem",
            }}
          >
            <div>
              <label
                htmlFor="student-ref-input"
                style={{
                  display: "block",
                  fontSize: "0.86rem",
                  fontWeight: 700,
                  marginBottom: "0.3rem",
                }}
              >
                User Reference
              </label>
              <input
                id="student-ref-input"
                type="text"
                className="input-field"
                style={{ width: "100%" }}
                value={studentRef}
                onChange={(e) => onStudentRefChange(e.target.value)}
                placeholder="e.g. guest@concepttrace.app"
              />
            </div>

            <div>
              <label
                htmlFor="home-stdin-input"
                style={{
                  display: "block",
                  fontSize: "0.86rem",
                  fontWeight: 700,
                  marginBottom: "0.3rem",
                }}
              >
                Program Input (stdin) — Optional
              </label>
              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                <input
                  id="home-stdin-input"
                  type="text"
                  className="input-field"
                  style={{ flex: 1, minWidth: "200px" }}
                  value={stdinInput}
                  onChange={(e) => onStdinInputChange?.(e.target.value)}
                  placeholder="Optional input values (e.g., 5 7 for scanf / cin / input)"
                />
                {stdinInput && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => onStdinInputChange?.("")}
                  >
                    Clear Input
                  </button>
                )}
              </div>
            </div>

            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={loading || !sourceCode.trim() || !studentRef.trim()}
                onClick={onCheckAndAnalyze}
              >
                {loading ? "Checking Code..." : "Check & Analyze Code"}
              </button>

              <button
                type="button"
                className="btn btn-amber"
                disabled={simLoading || !sourceCode.trim()}
                onClick={() => onRunSimulation?.()}
              >
                {simLoading ? "Simulating..." : "Run & Visualize Process"}
              </button>
            </div>
          </div>

          <DiagnosticReportPanel
            diagnostics={diagnostics}
            analysis={analysis}
            onOpenSimulator={onOpenSimulator}
            onStartProbe={onStartProbe}
            loading={loading}
          />

          <ProgramOutputPanel
            diagnostics={diagnostics}
            simulationSummary={simulationSummary}
            complexityData={complexityData}
            stdinInput={stdinInput}
          />

          <ComplexityOptimizationPanel
            complexityData={complexityData}
            sourceCode={sourceCode}
            language={language}
          />
        </section>
      </div>

      {simError && (
        <div className="alert-box alert-error" role="alert">
          <strong>Simulator Error:</strong> {simError}
        </div>
      )}

      {simulation && (
        <ErrorBoundary componentName="Inline Step Simulator">
          <ExecutionSimulator
            sourceCode={sourceCode}
            language={language}
            stdinInput={stdinInput}
            onStdinInputChange={onStdinInputChange}
            onSourceCodeChange={onSourceCodeChange}
            onLanguageChange={onLanguageChange}
            onRunSimulation={onRunSimulation}
            simLoading={simLoading}
            simulation={simulation}
            issues={diagnostics?.whats_wrong || []}
            evidence={analysis?.evidence || []}
          />
        </ErrorBoundary>
      )}
    </div>
  );
}
