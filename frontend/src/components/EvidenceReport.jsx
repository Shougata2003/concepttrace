import { useMemo } from "react";
import StatusBadge from "./StatusBadge.jsx";

function buildTraceChains(evidenceGraph) {
  const nodes = evidenceGraph?.nodes || [];
  const edges = evidenceGraph?.edges || [];
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const parents = new Map();
  for (const edge of edges) {
    if (!parents.has(edge.target)) {
      parents.set(edge.target, []);
    }
    parents.get(edge.target).push(edge.source);
  }

  const findings = nodes.filter((n) => n.node_type === "FINDING");
  return findings.map((finding, idx) => {
    const queue = [finding.id];
    const visited = new Set([finding.id]);
    const collected = [];
    while (queue.length > 0) {
      const curr = queue.shift();
      const node = nodeMap.get(curr);
      if (node) {
        collected.push(node);
      }
      for (const p of parents.get(curr) || []) {
        if (!visited.has(p)) {
          visited.add(p);
          queue.push(p);
        }
      }
    }

    return {
      index: idx,
      finding,
      spans: collected.filter((n) => n.node_type === "CODE_SPAN"),
      concepts: collected.filter((n) => n.node_type === "CONCEPT"),
      probe: collected.find((n) => n.node_type === "COUNTERFACTUAL_PROBE") || null,
      response: collected.find((n) => n.node_type === "STUDENT_RESPONSE") || null,
      rubrics: collected.filter((n) => n.node_type === "RUBRIC_CRITERION"),
    };
  });
}

export default function EvidenceReport({
  report,
  onReviewEvent,
  reviewingEventId,
}) {
  const chains = useMemo(
    () => buildTraceChains(report?.evidence_graph),
    [report?.evidence_graph]
  );

  if (!report) {
    return null;
  }

  const answeredEvents = (report.events || []).filter((ev) => ev.answer !== null);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <section className="panel" aria-labelledby="report-summary-heading">
        <div className="panel-header">
          <div>
            <h2 id="report-summary-heading" className="panel-title">
              Auditable Assessment Report · Assessment #{report.assessment_id}
            </h2>
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
              {report.summary}
            </p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <StatusBadge
              status={report.evidence_graph?.traceability_complete ? "CONFIRMED" : "FAIL"}
              labelOverride={
                report.evidence_graph?.traceability_complete
                  ? "Traceability Complete"
                  : "Traceability Incomplete"
              }
            />
            {report.human_review_required && (
              <StatusBadge status="human_review_required" />
            )}
          </div>
        </div>

        <div className="grid-2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
          {(report.concept_outcomes || []).map((outcome) => (
            <div
              key={outcome.concept}
              className="evidence-item"
              style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                <strong style={{ fontSize: "0.9rem" }}>{outcome.concept}</strong>
                <StatusBadge status={outcome.status} />
              </div>
              <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                Uncertainty U(c): <strong>{Number(outcome.uncertainty).toFixed(2)}</strong> ·
                Importance I(c): <strong>{Number(outcome.importance).toFixed(2)}</strong> ·
                Relevance R(c): <strong>{Number(outcome.relevance).toFixed(2)}</strong>
              </div>
              <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                Probes asked: {outcome.question_count}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel" aria-labelledby="evidence-graph-heading">
        <div className="panel-header">
          <h2 id="evidence-graph-heading" className="panel-title">
            Evidence Graph (Code Span → Concept → Probe → Response → Rubric → Verdict)
          </h2>
          <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
            {chains.length} traced finding(s) · {report.evidence_graph?.edges?.length || 0} DAG edges
          </span>
        </div>

        {chains.length === 0 ? (
          <p style={{ color: "var(--text-secondary)", margin: 0 }}>
            No answered probe findings recorded yet.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            {chains.map((chain) => {
              const matchedEvent = answeredEvents[chain.index];
              const eventId = matchedEvent?.event_id;
              const isBusy = reviewingEventId === eventId;

              return (
                <article
                  key={chain.finding.id}
                  style={{
                    border: "1px solid var(--border-strong)",
                    borderRadius: "10px",
                    padding: "1rem",
                    background: "var(--bg-panel-alt)",
                  }}
                >
                  <div className="trace-chain">
                    <div className="trace-node-card">
                      <span className="trace-node-label">1. AST Code Span</span>
                      {chain.spans.length === 0 ? (
                        <span style={{ fontSize: "0.82rem", color: "var(--accent-red)" }}>
                          Unlinked code span
                        </span>
                      ) : (
                        chain.spans.map((sp) => (
                          <div key={sp.id}>
                            <div style={{ fontSize: "0.82rem", fontWeight: 700 }}>
                              Lines {sp.start_line}–{sp.end_line}
                            </div>
                            <pre
                              style={{
                                margin: "0.35rem 0 0",
                                padding: "0.4rem",
                                borderRadius: "6px",
                                background: "#0f172a",
                                fontFamily: "var(--font-mono)",
                                fontSize: "0.74rem",
                                overflowX: "auto",
                              }}
                            >
                              {sp.snippet}
                            </pre>
                          </div>
                        ))
                      )}
                    </div>

                    <div className="trace-node-card">
                      <span className="trace-node-label">2. Concept</span>
                      {chain.concepts.map((c) => (
                        <div key={c.id} style={{ fontWeight: 700, fontSize: "0.88rem" }}>
                          {c.concept}
                        </div>
                      ))}
                      {matchedEvent && (
                        <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                          Q{matchedEvent.question_number} · {matchedEvent.probe_mode}
                        </span>
                      )}
                    </div>

                    <div className="trace-node-card">
                      <span className="trace-node-label">3. Counterfactual Probe</span>
                      <div style={{ fontSize: "0.82rem", fontWeight: 600 }}>
                        {chain.probe?.template_id} ({chain.probe?.question_type})
                      </div>
                      <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                        {chain.probe?.prompt}
                      </p>
                    </div>

                    <div className="trace-node-card">
                      <span className="trace-node-label">4. Student Response</span>
                      <p style={{ margin: 0, fontSize: "0.82rem" }}>
                        {chain.response?.response || matchedEvent?.answer || "—"}
                      </p>
                    </div>

                    <div className="trace-node-card">
                      <span className="trace-node-label">5. Rubric Invariants</span>
                      {chain.rubrics.length === 0 ? (
                        <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                          No invariants recorded
                        </span>
                      ) : (
                        <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                          {chain.rubrics.map((rub) => (
                            <div
                              key={rub.id}
                              style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}
                            >
                              <strong style={{ fontSize: "0.78rem" }}>{rub.criterion_id}</strong>
                              <StatusBadge status={rub.status} />
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="trace-node-card">
                      <span className="trace-node-label">6. Verdict & Uncertainty</span>
                      <StatusBadge status={chain.finding.evaluation_status} />
                      <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                        Evaluator confidence:{" "}
                        <strong>{(Number(chain.finding.evaluator_confidence) * 100).toFixed(0)}%</strong>
                      </div>
                      <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                        Human review:{" "}
                        <strong>{chain.finding.human_review_required ? "Required" : "Not required"}</strong>
                      </div>
                      {matchedEvent?.rationale && (
                        <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                          {matchedEvent.rationale}
                        </div>
                      )}
                    </div>
                  </div>

                  {eventId && (
                    <div
                      style={{
                        marginTop: "0.85rem",
                        paddingTop: "0.75rem",
                        borderTop: "1px solid var(--border-subtle)",
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "0.75rem",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                        <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                          Educator Review Status:
                        </span>
                        {matchedEvent.educator_review_status ? (
                          <StatusBadge status={matchedEvent.educator_review_status} />
                        ) : (
                          <span className="badge badge-neutral">Pending Review</span>
                        )}
                      </div>

                      <div style={{ display: "flex", gap: "0.5rem" }}>
                        <button
                          type="button"
                          className="btn btn-green"
                          disabled={isBusy}
                          onClick={() => onReviewEvent(eventId, "CONFIRMED")}
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          className="btn btn-amber"
                          disabled={isBusy}
                          onClick={() => onReviewEvent(eventId, "OVERRIDDEN")}
                        >
                          Override
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
