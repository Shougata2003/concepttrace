import CodeEditor from "../components/CodeEditor.jsx";
import StatusBadge from "../components/StatusBadge.jsx";

export default function Home({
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
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      {error && (
        <div className="alert-box alert-error" role="alert">
          <strong>Submission / AST Error:</strong> {error}
        </div>
      )}

      <div className="grid-home">
        <CodeEditor
          sourceCode={sourceCode}
          onChange={onSourceCodeChange}
          evidence={analysis?.evidence || []}
          onSelectPresetAnswer={onSelectPresetAnswer}
          activePreset={activePreset}
        />

        <section className="panel" aria-labelledby="ast-inspector-heading">
          <div className="panel-header">
            <h2 id="ast-inspector-heading" className="panel-title">
              1. Submit &amp; AST Inspect
            </h2>
            {analysis && (
              <StatusBadge status="CONFIRMED" labelOverride={`Assessment #${analysis.assessment_id}`} />
            )}
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem", marginBottom: "1rem" }}>
            <div>
              <label
                htmlFor="student-ref-input"
                style={{ display: "block", fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.3rem" }}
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

          {!analysis ? (
            <div className="alert-box alert-info">
              Load the Linked-List Sample or paste Python code, then click{" "}
              <strong>Submit &amp; Extract AST Evidence</strong> to inspect static concept spans
              without executing submitted code.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              <div>
                <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)", marginBottom: "0.4rem" }}>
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
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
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
    </div>
  );
}
