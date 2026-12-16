import CodeEditor from "../components/CodeEditor.jsx";
import ExecutionSimulator, { CodeStructureSummary } from "../components/ExecutionSimulator.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { LANGUAGE_MAP } from "../data/languagePresets.js";

function LiveCheckingPipeline({ language, analysis, loading, error }) {
  const activeLang = LANGUAGE_MAP[language] || LANGUAGE_MAP.python;

  const parseStatus = loading
    ? "FOLLOWUP_REQUIRED"
    : error
      ? "FAIL"
      : analysis
        ? "PASS"
        : "UNTESTED";

  const parseDetail = loading
    ? `Parsing with ${activeLang.parserLabel}...`
    : error
      ? error
      : analysis
        ? `Verified via ${activeLang.parserLabel}`
        : "Ready to validate syntax and AST bounds";

  const evidenceItems = analysis?.evidence || [];
  const spanSummary = evidenceItems
    .map((ev) => `${ev.concept} (L${ev.start_line}–L${ev.end_line})`)
    .join(", ");

  const spanStatus = !analysis
    ? error
      ? "FAIL"
      : "UNTESTED"
    : evidenceItems.length > 0
      ? "PASS"
      : "FOLLOWUP_REQUIRED";

  const bindingTargets = evidenceItems
    .map((ev) => {
      const m = ev.metadata || {};
      if (m.pointer_variable) {
        return `ptr=${m.pointer_variable}, attr=${m.next_attribute || "next"}`;
      }
      if (m.name) {
        return `fn=${m.name}`;
      }
      if (m.loop_type) {
        return `loop=${m.loop_type}`;
      }
      return ev.concept;
    })
    .slice(0, 3)
    .join(" · ");

  const bindingStatus = !analysis
    ? "UNTESTED"
    : evidenceItems.length > 0
      ? "PASS"
      : "FOLLOWUP_REQUIRED";

  return (
    <div className="pipeline-panel" aria-live="polite" aria-label="Live checking pipeline">
      <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-secondary)" }}>
        Live Deterministic Checking Pipeline ({activeLang.label})
      </div>

      <div className="pipeline-stage">
        <div>
          <strong>1. Static Grammar &amp; AST Parse</strong>
          <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>{parseDetail}</div>
        </div>
        <StatusBadge
          status={parseStatus}
          labelOverride={
            parseStatus === "UNTESTED"
              ? "Pending"
              : parseStatus === "FOLLOWUP_REQUIRED"
                ? "Checking"
                : undefined
          }
        />
      </div>

      <div className="pipeline-stage">
        <div>
          <strong>2. Concept &amp; Pointer Span Extraction</strong>
          <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>
            {analysis
              ? spanSummary || "No enabled concepts matched"
              : "Extracts exact line spans without executing code"}
          </div>
        </div>
        <StatusBadge
          status={spanStatus}
          labelOverride={
            spanStatus === "UNTESTED"
              ? "Pending"
              : spanStatus === "FOLLOWUP_REQUIRED"
                ? "0 Concepts"
                : undefined
          }
        />
      </div>

      <div className="pipeline-stage">
        <div>
          <strong>3. Counterfactual Invariant Binding</strong>
          <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>
            {analysis && evidenceItems.length > 0
              ? bindingTargets
              : "Binds pointer/loop/function targets for counterfactual probes"}
          </div>
        </div>
        <StatusBadge
          status={bindingStatus}
          labelOverride={
            bindingStatus === "UNTESTED"
              ? "Pending"
              : bindingStatus === "FOLLOWUP_REQUIRED"
                ? "No Targets"
                : undefined
          }
        />
      </div>
    </div>
  );
}

export default function Home({
  language,
  onLanguageChange,
  topicId,
  onTopicChange,
  studentRef,
  onStudentRefChange,
  sourceCode,
  onSourceCodeChange,
  onSelectPresetAnswer,
  activePreset,
  analysis,
  loading,
  error,
  onSubmitAndAnalyze,
  onStartProbe,
  simulation,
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
          topicId={topicId}
          onTopicChange={onTopicChange}
          sourceCode={sourceCode}
          onChange={onSourceCodeChange}
          evidence={analysis?.evidence || []}
          onSelectPresetAnswer={onSelectPresetAnswer}
          activePreset={activePreset}
        />

        <section className="panel" aria-labelledby="ast-inspector-heading">
          <div className="panel-header">
            <h2 id="ast-inspector-heading" className="panel-title">
              1. Submit &amp; AST Inspect ({activeLang.label})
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
                  fontSize: "0.82rem",
                  fontWeight: 700,
                  marginBottom: "0.3rem",
                }}
              >
                Student Reference ID
              </label>
              <input
                id="student-ref-input"
                type="text"
                className="input-field"
                style={{ width: "100%" }}
                value={studentRef}
                onChange={(e) => onStudentRefChange(e.target.value)}
                placeholder="e.g. demo_student_01"
              />
            </div>

            <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={loading || !sourceCode.trim() || !studentRef.trim()}
                onClick={onSubmitAndAnalyze}
              >
                {loading ? "Parsing AST..." : "Submit & Extract AST Evidence"}
              </button>

              <button
                type="button"
                className="btn btn-amber"
                disabled={simLoading || !sourceCode.trim()}
                onClick={onRunSimulation}
              >
                {simLoading ? "Simulating..." : "Run & Visualize Process"}
              </button>

              {analysis && (
                <button
                  type="button"
                  className="btn btn-green"
                  disabled={loading || analysis.detected_concepts.length === 0}
                  onClick={onStartProbe}
                >
                  Start Adaptive Counterfactual Probe →
                </button>
              )}
            </div>
          </div>

          <LiveCheckingPipeline
            language={language}
            analysis={analysis}
            loading={loading}
            error={error}
          />

          {simulation?.code_structure_report && (
            <div style={{ marginBottom: "0.9rem" }}>
              <CodeStructureSummary report={simulation.code_structure_report} />
            </div>
          )}

          {analysis && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              <div>
                <div
                  style={{
                    fontSize: "0.8rem",
                    fontWeight: 700,
                    color: "var(--text-secondary)",
                    marginBottom: "0.4rem",
                  }}
                >
                  Detected Enabled Concepts ({analysis.detected_concepts.length})
                </div>
                {analysis.detected_concepts.length === 0 ? (
                  <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--text-muted)" }}>
                    No enabled AST concepts detected in this code.
                  </p>
                ) : (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }}>
                    {analysis.detected_concepts.map((concept) => (
                      <StatusBadge key={concept} status="COUNTERFACTUAL" labelOverride={concept} />
                    ))}
                  </div>
                )}
              </div>

              <div className="evidence-list">
                {analysis.evidence.map((item) => (
                  <div key={item.id} className="evidence-item">
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "0.5rem",
                      }}
                    >
                      <strong style={{ fontSize: "0.86rem" }}>
                        {item.concept} · Lines {item.start_line}–{item.end_line}
                      </strong>
                      <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                        Confidence {(item.detector_confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <pre>{item.snippet}</pre>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      </div>

      {simError && (
        <div className="alert-box alert-error" role="alert">
          <strong>Simulator Error:</strong> {simError}
        </div>
      )}

      <ExecutionSimulator sourceCode={sourceCode} simulation={simulation} />
    </div>
  );
}
