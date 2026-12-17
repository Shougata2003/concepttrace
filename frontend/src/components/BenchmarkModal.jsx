import { useEffect } from "react";
import StatusBadge from "./StatusBadge.jsx";

export default function BenchmarkModal({
  isOpen,
  onClose,
  benchmark,
  loading,
  error,
}) {
  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="benchmark-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="modal-content">
        <div className="panel-header">
          <div>
            <h2 id="benchmark-modal-title" className="panel-title">
              Method A (Fixed Baseline) vs. Method B (ConceptTrace Adaptive)
            </h2>
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.84rem", color: "var(--text-secondary)" }}>
              Controlled reference comparison on <code>linked_list_example.py</code> (independent of your active editor file).
            </p>
          </div>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
        </div>

        {loading && <p>Running benchmark comparison...</p>}
        {error && <div className="alert-box alert-error">{error}</div>}

        {benchmark && !loading && (
          <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            <div className="alert-box alert-info">
              <strong>Methodology:</strong>{" "}
              Deterministic comparison evaluating a Fixed Explanation Baseline (Method A) against ConceptTrace Adaptive Probing (Method B) using two reference reasoning profiles (Deep Reasoner vs. Surface Summary) over 3 concepts and 3 rubric invariants.
              {benchmark.metrics?.benchmark_duration_ms !== undefined && (
                <span style={{ marginLeft: "0.5rem", fontWeight: 700 }}>
                  (Measured runtime: {Number(benchmark.metrics.benchmark_duration_ms).toFixed(2)} ms)
                </span>
              )}
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(195px, 1fr))",
                gap: "0.75rem",
              }}
            >
              <div className="evidence-item">
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Hidden Gap Detection
                </div>
                <div style={{ fontSize: "1.06rem", fontWeight: 700, marginTop: "0.2rem" }}>
                  Method A: {(benchmark.metrics.hidden_gap_detection.method_a_rate * 100).toFixed(0)}% ·
                  Method B: {(benchmark.metrics.hidden_gap_detection.method_b_rate * 100).toFixed(0)}%
                </div>
              </div>
              <div className="evidence-item">
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Evidence Traceability
                </div>
                <div style={{ fontSize: "1.06rem", fontWeight: 700, marginTop: "0.2rem" }}>
                  Method A: {(benchmark.metrics.evidence_traceability.method_a_rate * 100).toFixed(0)}% ·
                  Method B: {(benchmark.metrics.evidence_traceability.method_b_rate * 100).toFixed(0)}%
                </div>
              </div>
              <div className="evidence-item">
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Uncertainty Calibration Gap (ΔU)
                </div>
                <div style={{ fontSize: "1.06rem", fontWeight: 700, marginTop: "0.2rem" }}>
                  ΔU = {Number(benchmark.metrics.uncertainty_calibration.method_b_uncertainty_gap).toFixed(2)}
                </div>
              </div>
              <div className="evidence-item">
                <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Concept Coverage (Method B)
                </div>
                <div style={{ fontSize: "1.06rem", fontWeight: 700, marginTop: "0.2rem" }}>
                  {benchmark.metrics.concept_coverage.method_b_concepts_available} concepts ·{" "}
                  {benchmark.metrics.concept_coverage.method_b_invariants_per_probe} invariants
                </div>
              </div>
            </div>

            <div className="evidence-item" style={{ fontSize: "0.82rem", color: "var(--text-secondary)", lineHeight: 1.6 }}>
              <strong style={{ display: "block", marginBottom: "0.3rem", color: "var(--text-primary)" }}>
                Metric Definitions
              </strong>
              <div>
                <strong>Hidden Gap Detection:</strong> Share of incomplete/surface answers where missing edge-case understanding was caught.
              </div>
              <div>
                <strong>Evidence Traceability:</strong> Share of verdicts linked directly to exact AST line ranges and rubric checks.
              </div>
              <div>
                <strong>Uncertainty Calibration Gap (ΔU):</strong> Separation in uncertainty score between complete and surface reasoning profiles (
                {Number(benchmark.metrics.uncertainty_calibration.student_b_uncertainty).toFixed(2)} −{" "}
                {Number(benchmark.metrics.uncertainty_calibration.student_a_uncertainty).toFixed(2)} ={" "}
                {Number(benchmark.metrics.uncertainty_calibration.method_b_uncertainty_gap).toFixed(2)}).
              </div>
            </div>

            <div style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Reference Reasoning Profile</th>
                    <th>Method A: Fixed Explanation</th>
                    <th>Method B: ConceptTrace Adaptive</th>
                    <th>Hidden Gap Detected</th>
                    <th>Traceable Graph</th>
                  </tr>
                </thead>
                <tbody>
                  {(benchmark.cases || []).map((item) => (
                    <tr key={item.student_profile}>
                      <td>
                        <strong>{item.student_profile}</strong>
                        <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)", marginTop: "0.25rem" }}>
                          &ldquo;{item.response_summary}&rdquo;
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={item.method_a.verdict} />
                        <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)", marginTop: "0.3rem" }}>
                          U = {Number(item.method_a.uncertainty).toFixed(2)}
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={item.method_b.final_evaluation_status} />
                        <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)", marginTop: "0.3rem" }}>
                          U = {Number(item.method_b.final_uncertainty).toFixed(2)}
                        </div>
                      </td>
                      <td>
                        <StatusBadge
                          status={item.method_b.hidden_gap_detected ? "FOLLOWUP_REQUIRED" : "CONFIRMED"}
                          labelOverride={item.method_b.hidden_gap_detected ? "Gap Exposed" : "No Gap"}
                        />
                      </td>
                      <td>
                        <StatusBadge
                          status={item.method_b.traceability_complete ? "CONFIRMED" : "FAIL"}
                          labelOverride={item.method_b.traceability_complete ? "Complete" : "Incomplete"}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
