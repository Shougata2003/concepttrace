import EvidenceReport from "../components/EvidenceReport.jsx";

export default function Report({
  report,
  loading,
  error,
  onRefresh,
  onReviewEvent,
  reviewingEventId,
  onBackToStart,
  onJumpToProbe,
  onJumpToAnalyzer,
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.75rem" }}>
        <button type="button" className="btn" onClick={onBackToStart}>
          ← New Code Submission
        </button>
        <button type="button" className="btn" disabled={loading} onClick={onRefresh}>
          {loading ? "Refreshing..." : "Refresh Report"}
        </button>
      </div>

      {error && (
        <div className="alert-box alert-error" role="alert">
          <strong>Report Error:</strong> {error}
        </div>
      )}

      {loading && !report && (
        <div className="panel">Loading auditable Evidence Proof report...</div>
      )}

      <EvidenceReport
        report={report}
        onReviewEvent={onReviewEvent}
        reviewingEventId={reviewingEventId}
        onJumpToProbe={onJumpToProbe}
        onJumpToAnalyzer={onJumpToAnalyzer}
      />
    </div>
  );
}
