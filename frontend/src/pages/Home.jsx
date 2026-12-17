import { useEffect, useState } from "react";
import CodeEditor from "../components/CodeEditor.jsx";
import ErrorBoundary from "../components/ErrorBoundary.jsx";
import ExecutionSimulator, { CodeStructureSummary } from "../components/ExecutionSimulator.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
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

function ComplexityOptimizationTab({ complexityData, sourceCode, language }) {
  const [showCompare, setShowCompare] = useState(false);
  const [copiedOpt, setCopiedOpt] = useState(false);

  if (!complexityData) {
    return (
      <div className="alert-box alert-info">
        Click <strong>Analyze</strong> or <strong>▶ Run</strong> to inspect Time &amp; Space complexity and see verified optimization suggestions.
      </div>
    );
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
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }} aria-label="Complexity and Optimization">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          <strong style={{ fontSize: "0.95rem" }}>Big-O Complexity &amp; Optimization</strong>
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
        <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
          Signals: {signals.join(" · ")}
        </div>
      )}

      <div className="grid-2" style={{ gap: "0.75rem" }}>
        <div className="evidence-item">
          <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase" }}>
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
          className="evidence-item"
          style={opt.available ? { borderColor: "var(--accent-green)" } : undefined}
        >
          <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase" }}>
            {opt.available ? `Suggested: ${opt.title}` : "Optimization Status"}
          </div>
          <div
            style={{
              fontSize: "0.96rem",
              fontWeight: 700,
              marginTop: "0.25rem",
              fontFamily: "var(--font-mono)",
              color: opt.available ? "var(--accent-green)" : "var(--text-primary)",
            }}
          >
            Time: {opt.time || orig.time || "N/A"} · Space: {opt.space || orig.space || "N/A"}
          </div>
          <p style={{ margin: "0.3rem 0 0", fontSize: "0.82rem", color: "var(--text-secondary)" }}>
            {opt.explanation || "Already well-structured — no major asymptotic speedup detected."}
          </p>
        </div>
      </div>

      {opt.available && opt.optimized_code && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
            <button
              type="button"
              className={`btn ${showCompare ? "btn-primary" : ""}`}
              onClick={() => setShowCompare((prev) => !prev)}
            >
              {showCompare ? "Hide Original vs. Optimized" : "Compare Original vs. Optimized"}
            </button>
            <button type="button" className="btn" onClick={handleCopyOptimized}>
              {copiedOpt ? "Copied Optimized Code" : "Copy Optimized Code"}
            </button>
          </div>

          {showCompare && (
            <div className="grid-2" style={{ gap: "0.75rem" }}>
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

function ReportTabPanel({
  diagnostics,
  analysis,
  isPython = true,
  onOpenSimulator,
  onOpenOptimize,
  onStartProbe,
  loading,
}) {
  if (!diagnostics) {
    return (
      <div className="evidence-item" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
        <strong style={{ fontSize: "0.95rem", color: "var(--text-heading)" }}>
          Ready to Inspect Your Code
        </strong>
        <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--text-secondary)" }}>
          Write or paste code on the left, pick a language, and run <strong>Analyze</strong> or <strong>{isPython ? "▶ Run" : "▶ Check"}</strong>:
        </p>
        <ul style={{ margin: 0, paddingLeft: "1.2rem", fontSize: "0.85rem", color: "var(--text-secondary)", display: "flex", flexDirection: "column", gap: "0.35rem" }}>
          <li>Static syntax, pointer safety, bounds, and variable diagnostics with line hints (all 8 languages).</li>
          <li>Auto Topic/DSA classification, Big-O Time &amp; Space estimates, and verified optimizations (all 8 languages).</li>
          <li>Counterfactual Logic Probes with 5-step Evidence Proof reports (all 8 languages), plus Python step-by-step execution tracing.</li>
        </ul>
      </div>
    );
  }

  const isValid = Boolean(diagnostics.is_valid);
  const whatsRight = diagnostics.whats_right || [];
  const whatsWrong = diagnostics.whats_wrong || [];
  const structure = diagnostics.structure_summary;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }} aria-live="polite" aria-label="Code Diagnostic Report">
      <div
        className={`alert-box ${isValid ? "alert-info" : "alert-error"}`}
        style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.6rem" }}
      >
        <div>
          <strong style={{ fontSize: "0.96rem" }}>
            {isValid ? "Code Passed All Checks" : "Issues Found in Code"}
          </strong>
          {structure?.plain_english_summary && (
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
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
        <div className="evidence-item" style={{ borderColor: "var(--accent-red)", background: "rgba(239, 68, 68, 0.07)" }}>
          <strong style={{ fontSize: "0.9rem", color: "var(--accent-red)" }}>
            Issues Found ({whatsWrong.length})
          </strong>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem", marginTop: "0.5rem" }}>
            {whatsWrong.map((issue, idx) => (
              <div
                key={`${issue.category}-${idx}`}
                style={{
                  padding: "0.55rem 0.7rem",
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
                <p style={{ margin: "0.28rem 0 0.2rem", fontSize: "0.86rem", color: "var(--text-primary)" }}>
                  {String(issue?.message ?? "")}
                </p>
                <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--accent-amber)", fontWeight: 600 }}>
                  <strong>Fix Hint:</strong> {String(issue?.fix_hint ?? "")}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {whatsRight.length > 0 && (
        <div className="evidence-item" style={{ borderColor: "var(--accent-green)", background: "rgba(16, 185, 129, 0.06)" }}>
          <strong style={{ fontSize: "0.9rem", color: "var(--accent-green)" }}>
            Verified Checks ({whatsRight.length})
          </strong>
          <ul style={{ margin: "0.45rem 0 0", paddingLeft: "1.2rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
            {whatsRight.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
        {isPython ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={!isValid || loading}
            onClick={onOpenSimulator}
          >
            Open Step Simulator →
          </button>
        ) : (
          <button
            type="button"
            className="btn btn-primary"
            disabled={!isValid || loading}
            onClick={onOpenOptimize}
          >
            View Optimize &amp; Big-O →
          </button>
        )}

        {analysis && (
          <button
            type="button"
            className="btn"
            disabled={!isValid || loading || !Array.isArray(analysis.detected_concepts) || analysis.detected_concepts.length === 0}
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
  isGuest = false,
  onOpenAuthModal,
  requestedRightTab = null,
  onClearRequestedRightTab,
}) {
  const [rightTab, setRightTab] = useState("report");
  const [drawerOpen, setDrawerOpen] = useState(true);
  const [drawerTab, setDrawerTab] = useState("output");
  const [expandedEditor, setExpandedEditor] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [copiedOut, setCopiedOut] = useState(false);
  const [focusLineRequest, setFocusLineRequest] = useState(null);

  useEffect(() => {
    if (requestedRightTab) {
      setRightTab(requestedRightTab);
      onClearRequestedRightTab?.();
    }
  }, [requestedRightTab, onClearRequestedRightTab]);

  const isPython = String(language || "python").toLowerCase() === "python";
  const issues = diagnostics?.whats_wrong || [];
  const hasIssues = diagnostics && !diagnostics.is_valid;
  const isStaticOnly =
    simulationSummary?.status === "static_only" ||
    simulationSummary?.execution_supported === false ||
    (!isPython && Boolean(simulationSummary));
  const needsInputNotice =
    isPython &&
    !isStaticOnly &&
    !hasIssues &&
    Boolean(simulationSummary?.needs_input) &&
    !(stdinInput || "").trim();
  const promptList = (simulationSummary?.input_prompts || []).join(", ") || "program values";
  const hasOutput =
    !isStaticOnly &&
    simulationSummary &&
    simulationSummary.final_output !== undefined &&
    simulationSummary.final_output !== null &&
    simulationSummary.final_output !== "";

  useEffect(() => {
    if (issues.length > 0 && hasIssues) {
      setDrawerOpen(true);
      setDrawerTab("issues");
    } else if (needsInputNotice) {
      setDrawerOpen(true);
      setDrawerTab("input");
    } else if (simulationSummary && !hasIssues) {
      setDrawerOpen(true);
      setDrawerTab("output");
    }
  }, [issues.length, hasIssues, needsInputNotice, simulationSummary]);

  let outputText = isPython
    ? "Click ▶ Run or Analyze to inspect Python step execution and static stdout output."
    : "Click ▶ Check or Analyze for static diagnostics, Big-O complexity, optimization, and logic probes.";
  let outputColor = "var(--text-muted)";
  let outputStatus = "COUNTERFACTUAL";
  let outputLabel = "Idle";

  const hasTraceIssues =
    !isStaticOnly &&
    (simulationSummary?.status === "error" ||
      simulationSummary?.status === "partial" ||
      Boolean(simulationSummary?.partial_trace) ||
      (simulationSummary?.errors_and_hints || []).length > 0);
  if (hasIssues) {
    outputText = "Fix syntax or validation errors in Issues to continue.";
    outputColor = "var(--accent-red)";
    outputStatus = "FAIL";
    outputLabel = "Issues Found";
  } else if (isStaticOnly) {
    outputStatus = "COUNTERFACTUAL";
    outputLabel = "Static Analysis Only";
    outputColor = "var(--text-secondary)";
    outputText =
      simulationSummary?.status_message ||
      "Static analysis, Big-O complexity, optimization, and logic probes are available for this language. Step-by-step execution and console output tracing are scoped to Python.";
  } else if (hasTraceIssues) {
    outputStatus = "FAIL";
    outputLabel =
      simulationSummary?.status === "partial" || simulationSummary?.partial_trace
        ? "Partial Trace"
        : "Trace Issue";
    const firstIssue = (simulationSummary?.errors_and_hints || [])[0];
    const cleanIssueMsg = String(firstIssue?.message || "Execution stopped early.").replace(/`/g, "");
    outputText = hasOutput
      ? `${simulationSummary.final_output}\n\n[${outputLabel} on Line ${firstIssue?.line_number || "?"}]: ${cleanIssueMsg}`
      : `${outputLabel} (Line ${firstIssue?.line_number || "?"}): ${cleanIssueMsg}`;
    outputColor = "var(--accent-red)";
  } else if (needsInputNotice || simulationSummary?.status === "needs_input") {
    outputStatus = "FOLLOWUP_REQUIRED";
    outputLabel = "Awaiting Input";
    outputText = hasOutput
      ? simulationSummary.final_output
      : `Program is waiting for stdin input (${promptList}).`;
    outputColor = "var(--accent-amber)";
  } else if (simulationSummary?.incomplete_output) {
    outputStatus = "FOLLOWUP_REQUIRED";
    outputLabel = "Step Limit Reached";
    outputText = hasOutput
      ? `${simulationSummary.final_output}\n[Trace stopped cleanly at bounded execution limit]`
      : "Bounded execution limit reached before producing output.";
    outputColor = "var(--accent-amber)";
  } else if (simulationSummary) {
    outputStatus = "CONFIRMED";
    outputLabel = "Exit 0 · Static Trace";
    if (hasOutput) {
      outputText = simulationSummary.final_output;
      outputColor = "var(--stdout-text)";
    } else {
      outputText = "Program finished with no console output.";
      outputColor = "var(--stdout-muted)";
    }
  }

  const handleCopyOutput = async () => {
    if (!hasOutput) {
      return;
    }
    try {
      await navigator.clipboard?.writeText(simulationSummary.final_output);
      setCopiedOut(true);
      window.setTimeout(() => setCopiedOut(false), 1600);
    } catch {
      // Ignore clipboard failures.
    }
  };

  const detectedTopic =
    complexityData?.detected_topic ||
    diagnostics?.structure_summary?.detected_topic ||
    diagnostics?.structure_summary?.topic_classification ||
    null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
      {error && (
        <div className="alert-box alert-error" role="alert">
          <strong>Analysis Error:</strong> {error}
        </div>
      )}

      {simError && (
        <div className="alert-box alert-error" role="alert">
          <strong>Simulator Error:</strong> {simError}
        </div>
      )}

      <div className={`ide-split ${expandedEditor ? "ide-split-expanded" : ""}`}>
        {/* Left Pane: Code Editor + Collapsible Bottom Console Drawer */}
        <section className="ide-pane" aria-label="Code Editor Workspace">
          <CodeEditor
            language={language}
            onLanguageChange={onLanguageChange}
            sourceCode={sourceCode}
            onChange={onSourceCodeChange}
            evidence={analysis?.evidence || []}
            issues={issues}
            ideEmbedded
            minEditorHeight={400}
            focusLineRequest={focusLineRequest}
            ideToolbarRight={
              <>
                <button
                  type="button"
                  className="btn"
                  disabled={simLoading || !sourceCode.trim()}
                  onClick={() => onRunSimulation?.()}
                  style={{ padding: "0.35rem 0.72rem", fontSize: "0.82rem" }}
                >
                  {simLoading ? (isPython ? "Running..." : "Checking...") : (isPython ? "▶ Run" : "▶ Check")}
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={loading || !sourceCode.trim() || !studentRef.trim()}
                  onClick={onCheckAndAnalyze}
                  style={{ padding: "0.35rem 0.85rem", fontSize: "0.82rem" }}
                >
                  {loading ? "Analyzing..." : "Analyze"}
                </button>
              </>
            }
          />

          {/* Collapsible Bottom Console Drawer */}
          <div className="ide-drawer">
            <div className="ide-drawer-bar">
              <div className="ide-drawer-tabs" role="tablist" aria-label="Console drawer">
                <button
                  type="button"
                  className="btn"
                  onClick={() => setDrawerOpen((prev) => !prev)}
                  aria-expanded={drawerOpen}
                  style={{ padding: "0.2rem 0.5rem", fontSize: "0.75rem" }}
                  title={drawerOpen ? "Collapse console drawer" : "Expand console drawer"}
                >
                  {drawerOpen ? "▾ Console" : "▸ Console"}
                </button>

                <button
                  type="button"
                  role="tab"
                  className="ide-drawer-tab"
                  aria-selected={drawerOpen && drawerTab === "input"}
                  onClick={() => {
                    setDrawerOpen(true);
                    setDrawerTab("input");
                  }}
                >
                  Input (stdin)
                </button>

                <button
                  type="button"
                  role="tab"
                  className="ide-drawer-tab"
                  aria-selected={drawerOpen && drawerTab === "output"}
                  onClick={() => {
                    setDrawerOpen(true);
                    setDrawerTab("output");
                  }}
                >
                  Output (stdout)
                </button>

                <button
                  type="button"
                  role="tab"
                  className="ide-drawer-tab"
                  aria-selected={drawerOpen && drawerTab === "issues"}
                  onClick={() => {
                    setDrawerOpen(true);
                    setDrawerTab("issues");
                  }}
                >
                  Issues ({issues.length})
                </button>
              </div>

              {drawerTab === "output" && (
                <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                  <StatusBadge status={outputStatus} labelOverride={outputLabel} />
                  <button
                    type="button"
                    className="btn"
                    disabled={isStaticOnly || !hasOutput || hasIssues}
                    onClick={handleCopyOutput}
                    style={{ padding: "0.2rem 0.55rem", fontSize: "0.74rem" }}
                  >
                    {copiedOut ? "Copied" : "Copy"}
                  </button>
                </div>
              )}
            </div>

            {drawerOpen && (
              <div className="ide-drawer-body">
                {drawerTab === "input" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                    {!isPython && (
                      <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                        Optional Program Input (<code>stdin</code>) applies to Python execution tracing only.
                      </span>
                    )}
                    <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
                      <label htmlFor="ide-stdin-input" className="sr-only" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden" }}>
                        Program Input (stdin)
                      </label>
                      <input
                        id="ide-stdin-input"
                        type="text"
                        className="input-field"
                        style={{ flex: 1, minWidth: "200px" }}
                        value={stdinInput}
                        disabled={!isPython}
                        onChange={(e) => onStdinInputChange?.(e.target.value)}
                        placeholder={isPython ? "Optional stdin values (e.g. 5 7 for input())" : "stdin input (Python execution only)"}
                      />
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={!isPython || simLoading || !sourceCode.trim()}
                        onClick={() => onRunSimulation?.()}
                      >
                        Run With Input
                      </button>
                      <button
                        type="button"
                        className="btn"
                        disabled={!stdinInput}
                        onClick={() => onStdinInputChange?.("")}
                      >
                        Clear Input
                      </button>
                    </div>
                  </div>
                )}

                {drawerTab === "output" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                    {needsInputNotice && (
                      <div className="alert-box alert-amber" role="status" style={{ fontSize: "0.84rem" }}>
                        Waiting for input ({promptList}). Enter values in <strong>Input (stdin)</strong> and click <strong>Run With Input</strong>.
                      </div>
                    )}
                    <pre
                      className="stdout-terminal"
                      style={{ color: outputColor, fontSize: "0.88rem", lineHeight: 1.6, margin: 0 }}
                      aria-live="polite"
                    >
                      {outputText}
                    </pre>
                  </div>
                )}

                {drawerTab === "issues" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                    {issues.length === 0 ? (
                      <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                        No diagnostic issues detected.
                      </span>
                    ) : (
                      issues.map((issue, idx) => (
                        <button
                          key={`${issue.category}-${idx}`}
                          type="button"
                          className="ide-issue-row"
                          onClick={() => {
                            if (issue.line) {
                              setFocusLineRequest({ line: issue.line, seq: Date.now() });
                            }
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", width: "100%", gap: "0.5rem" }}>
                            <strong>
                              {issue.line ? `Line ${issue.line} · ` : ""}
                              {issue.category}
                            </strong>
                            <StatusBadge
                              status={issue?.severity === "error" ? "FAIL" : "FOLLOWUP_REQUIRED"}
                              labelOverride={String(issue?.severity || "warning").toUpperCase()}
                            />
                          </div>
                          <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                            {String(issue?.message ?? "")}
                          </span>
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Thin IDE Status Bar */}
          <div className="ide-status-bar">
            <div>
              {isGuest ? (
                <button
                  type="button"
                  className="footer-link"
                  style={{ fontSize: "0.75rem", color: "var(--accent-green)" }}
                  onClick={onOpenAuthModal}
                >
                  Sign in to save history
                </button>
              ) : (
                <span>Account: {studentRef}</span>
              )}
            </div>
            <span>Tab: 4 spaces · Esc then Tab to exit</span>
            <button
              type="button"
              className="btn"
              style={{ padding: "0.18rem 0.55rem", fontSize: "0.74rem" }}
              onClick={() => setExpandedEditor((prev) => !prev)}
            >
              {expandedEditor ? "Split View" : "Expand Editor"}
            </button>
          </div>
        </section>

        {/* Right Pane: Tabbed Diagnostics, Optimization & Summary Console */}
        {!expandedEditor && (
          <section className="ide-pane" aria-label="Diagnostics and Optimization Console">
            <div className="ide-tabs-bar">
              <div className="ide-tabs-group" role="tablist" aria-label="Inspector tabs">
                <button
                  type="button"
                  role="tab"
                  className="ide-tab-btn"
                  aria-selected={rightTab === "report"}
                  onClick={() => setRightTab("report")}
                >
                  Report
                </button>
                <button
                  type="button"
                  role="tab"
                  className="ide-tab-btn"
                  aria-selected={rightTab === "optimize"}
                  onClick={() => setRightTab("optimize")}
                >
                  Optimize
                </button>
                <button
                  type="button"
                  role="tab"
                  className="ide-tab-btn"
                  aria-selected={rightTab === "summary"}
                  onClick={() => setRightTab("summary")}
                >
                  Summary
                </button>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                {detectedTopic && (
                  <StatusBadge status="COUNTERFACTUAL" labelOverride={detectedTopic} />
                )}
                {analysis && (
                  <StatusBadge
                    status="CONFIRMED"
                    labelOverride={`Assessment #${analysis.assessment_id}`}
                  />
                )}
              </div>
            </div>

            <div className="ide-right-body">
              {rightTab === "report" && (
                <ReportTabPanel
                  diagnostics={diagnostics}
                  analysis={analysis}
                  isPython={isPython}
                  onOpenSimulator={onOpenSimulator}
                  onOpenOptimize={() => setRightTab("optimize")}
                  onStartProbe={onStartProbe}
                  loading={loading}
                />
              )}

              {rightTab === "optimize" && (
                <ComplexityOptimizationTab
                  complexityData={complexityData}
                  sourceCode={sourceCode}
                  language={language}
                />
              )}

              {rightTab === "summary" && (
                diagnostics?.structure_summary ? (
                  <CodeStructureSummary
                    report={{
                      ...diagnostics.structure_summary,
                      detected_topic: complexityData?.detected_topic || diagnostics.structure_summary.detected_topic,
                    }}
                  />
                ) : (
                  <div className="alert-box alert-info">
                    Run <strong>Analyze</strong> to populate declarations, inputs, outputs, functions, loops, and branches.
                  </div>
                )
              )}
            </div>
          </section>
        )}
      </div>

      {simulation && isPython && (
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
            issues={issues}
            evidence={analysis?.evidence || []}
            onJumpToOptimize={() => setRightTab("optimize")}
            onJumpToProbe={onStartProbe}
            hasPreparedProbe={Boolean(analysis?.detected_concepts?.length)}
          />
        </ErrorBoundary>
      )}

      {/* Subtle Floating Step Guide Chip */}
      <div className="ide-floating-guide">
        {guideOpen && (
          <div className="ide-guide-popover" role="dialog" aria-label="Workspace Step Guide">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.45rem" }}>
              <strong>Workspace Step Guide</strong>
              <button
                type="button"
                className="btn"
                style={{ padding: "0.15rem 0.45rem", fontSize: "0.74rem" }}
                onClick={() => setGuideOpen(false)}
              >
                Close
              </button>
            </div>
            <ul style={{ margin: "0 0 0.65rem", paddingLeft: "1.1rem", color: "var(--text-secondary)", display: "flex", flexDirection: "column", gap: "0.3rem" }}>
              <li><strong>{isPython ? "▶ Run" : "▶ Check"}:</strong> Runs static diagnostics, Topic/Big-O checks{isPython ? ", and Python stdout simulation" : " across 8 languages"}.</li>
              <li><strong>Analyze:</strong> Prepares Logic Probes and line-backed Evidence Proof chains across all 8 languages.</li>
              <li><strong>Input (stdin):</strong> Supply optional test values for Python <code>input()</code> tracing.</li>
              <li><strong>2. Simulate (PY):</strong> Step through Python lines, variables, call frames, and DP states.</li>
            </ul>
            <button
              type="button"
              className="btn btn-primary"
              style={{ width: "100%", fontSize: "0.8rem" }}
              disabled={!sourceCode.trim()}
              onClick={() => {
                setGuideOpen(false);
                if (isPython) {
                  onOpenSimulator?.();
                } else {
                  setRightTab("optimize");
                }
              }}
            >
              {isPython ? "Jump to 2. Simulate →" : "View Optimize & Big-O →"}
            </button>
          </div>
        )}

        <button
          type="button"
          className="btn"
          aria-expanded={guideOpen}
          onClick={() => setGuideOpen((prev) => !prev)}
          style={{ borderRadius: "999px", padding: "0.4rem 0.85rem", fontSize: "0.8rem" }}
        >
          {guideOpen ? "Hide Step Guide" : "? Step Guide"}
        </button>
      </div>
    </div>
  );
}
