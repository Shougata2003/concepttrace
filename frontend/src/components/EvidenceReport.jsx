import { useMemo, useState } from "react";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";
import SafeMarkdown from "./SafeMarkdown.jsx";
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

function getCoreImpactLabel(importance) {
  const val = Number(importance || 0);
  if (val >= 0.7) {
    return "High";
  }
  if (val >= 0.4) {
    return "Medium";
  }
  return "Baseline";
}

function HighlightedCodeSpan({ snippet, startLine = 1, language = "python" }) {
  const lines = String(snippet || "").split("\n");
  const tokenLines = tokenizeCodeLines(snippet || "", language);

  return (
    <div className="proof-code-box" role="region" aria-label={`Code lines starting at ${startLine}`}>
      {lines.map((line, idx) => {
        const lineTokens = tokenLines[idx] || [];
        return (
          <div key={idx} className="proof-code-line">
            <span className="proof-code-lineno">{startLine + idx}</span>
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

function ReasoningExcerpt({ text }) {
  const [expanded, setExpanded] = useState(false);
  const str = String(text || "—");
  const words = str.trim().split(/\s+/).filter(Boolean);
  const isLong = words.length > 90;
  const shown = isLong && !expanded ? `${words.slice(0, 90).join(" ")}...` : str;

  return (
    <div>
      <div className="proof-reasoning-scroll">
        <SafeMarkdown content={shown} />
      </div>
      {isLong && (
        <button
          type="button"
          className="btn"
          style={{ marginTop: "0.45rem", padding: "0.22rem 0.6rem", fontSize: "0.78rem" }}
          onClick={() => setExpanded((prev) => !prev)}
        >
          {expanded ? "Show less" : `Show more (${words.length} words)`}
        </button>
      )}
    </div>
  );
}

export default function EvidenceReport({
  report,
  onReviewEvent,
  reviewingEventId,
  onJumpToProbe,
  onJumpToAnalyzer,
}) {
  const chains = useMemo(
    () => buildTraceChains(report?.evidence_graph),
    [report?.evidence_graph]
  );

  if (!report) {
    return null;
  }

  const answeredEvents = (report.events || []).filter((ev) => ev.answer !== null);
  const outcomes = report.concept_outcomes || [];
  const nextUntested = outcomes.find(
    (o) => o.status === "UNTESTED" || o.status === "PENDING_PROBE"
  );
  const verifiedConcept = outcomes.find((o) => o.status === "RESOLVED");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <section className="panel" aria-labelledby="report-summary-heading">
        <div className="panel-header">
          <div>
            <h2 id="report-summary-heading" className="panel-title">
              Evidence Report · Assessment #{report.assessment_id}
            </h2>
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.88rem", color: "var(--text-secondary)" }}>
              {answeredEvents.length} answered probe(s) evaluated across {outcomes.length} detected concept(s).
            </p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <StatusBadge
              status={report.evidence_graph?.traceability_complete ? "CONFIRMED" : "FAIL"}
              labelOverride={
                report.evidence_graph?.traceability_complete
                  ? "Fully Verified Proof"
                  : "Traceability Incomplete"
              }
            />
            {report.human_review_required && (
              <StatusBadge status="human_review_required" />
            )}
          </div>
        </div>

        <details className="eval-accordion" style={{ marginBottom: "1rem" }}>
          <summary>How to read this report</summary>
          <ul className="eval-plain-list">
            <li>
              <strong>Verified Proof:</strong> Every finding links directly back to exact lines in your code, the question asked, and your answer.
            </li>
            <li>
              <strong>Confidence &amp; Core Impact:</strong> Shows how certain the verification is (higher percentage = lower uncertainty) and how central the concept is to the code.
            </li>
            <li>
              <strong>Tested Directly:</strong> Means AST/CST evidence came straight from constructs in your submitted file, not guesses.
            </li>
          </ul>
        </details>

        <div className="grid-2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
          {outcomes.map((outcome) => {
            const confPct = Math.round((1 - Number(outcome.uncertainty || 0)) * 100);
            const answeredCount = outcome.answered_probes ?? outcome.question_count ?? 0;
            const pendingCount = outcome.pending_probes ?? 0;
            const testedDirectly = Number(outcome.relevance || 0) >= 0.7;

            return (
              <div
                key={outcome.concept}
                className="evidence-item"
                style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
                  <strong style={{ fontSize: "0.94rem" }}>{outcome.concept}</strong>
                  <StatusBadge status={outcome.status} />
                </div>

                <div style={{ fontSize: "0.86rem", color: "var(--text-primary)", fontWeight: 600 }}>
                  Confidence: {confPct}% Verified · Core Impact: {getCoreImpactLabel(outcome.importance)}
                </div>

                <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                  {testedDirectly ? "Tested Directly" : "Indirect Signal"} ·{" "}
                  {answeredCount > 0
                    ? `Probes answered: ${answeredCount}`
                    : pendingCount > 0
                    ? "Probes answered: 0 (Queued next)"
                    : "Not tested yet"}
                </div>

                <div
                  style={{
                    fontSize: "0.75rem",
                    color: "var(--text-muted)",
                    display: "flex",
                    alignItems: "center",
                    gap: "0.35rem",
                    flexWrap: "wrap",
                  }}
                >
                  <span>
                    U(c) {Number(outcome.uncertainty).toFixed(2)} · I(c) {Number(outcome.importance).toFixed(2)} · R(c) {Number(outcome.relevance).toFixed(2)}
                  </span>
                  <span
                    className="metric-help-tip"
                    title="U(c): remaining uncertainty (0 = fully verified, 1 = untested). I(c): concept importance weight. R(c): detector confidence from your code."
                    aria-label="Metric definitions"
                  >
                    ?
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="panel" aria-labelledby="evidence-graph-heading">
        <div className="panel-header">
          <h2 id="evidence-graph-heading" className="panel-title">
            Evidence Proof Timeline
          </h2>
          <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
            {chains.length} verified chain(s) · {report.evidence_graph?.edges?.length || 0} proof edges
          </span>
        </div>

        {chains.length === 0 ? (
          <p style={{ color: "var(--text-secondary)", margin: 0 }}>
            No answered probe findings recorded yet. Answer at least one Logic Probe to generate proof chains.
          </p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "1.15rem" }}>
            {chains.map((chain) => {
              const matchedEvent = answeredEvents[chain.index];
              const eventId = matchedEvent?.event_id;
              const isBusy = reviewingEventId === eventId;
              const satisfiedCount = chain.rubrics.filter((r) => r.status === "SATISFIED").length;
              const totalRubrics = chain.rubrics.length;
              const findingConfPct = Math.round(Number(chain.finding.evaluator_confidence || 0) * 100);
              const reviewStatus = matchedEvent?.educator_review_status;

              return (
                <article
                  key={chain.finding.id}
                  style={{
                    border: "1px solid var(--border-strong)",
                    borderRadius: "10px",
                    padding: "1.1rem",
                    background: "var(--bg-panel-alt)",
                  }}
                >
                  <div className="proof-timeline">
                    {/* Step 1: Exact Code Lines Examined */}
                    <div className="proof-step-card">
                      <div className="proof-step-header">
                        <span className="proof-step-num">1</span>
                        <strong>Exact Code Lines Examined</strong>
                        {chain.concepts[0] && (
                          <span className="badge badge-neutral">{chain.concepts[0].concept}</span>
                        )}
                      </div>
                      {chain.spans.length === 0 ? (
                        <span style={{ fontSize: "0.84rem", color: "var(--accent-red)" }}>
                          Unlinked code span
                        </span>
                      ) : (
                        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                          {chain.spans.map((sp) => (
                            <div key={sp.id}>
                              <div style={{ fontSize: "0.82rem", fontWeight: 700, marginBottom: "0.35rem", color: "var(--text-secondary)" }}>
                                Lines {sp.start_line}–{sp.end_line}
                              </div>
                              {sp.snippet ? (
                                <HighlightedCodeSpan
                                  snippet={sp.snippet}
                                  startLine={sp.start_line}
                                  language={matchedEvent?.language || "python"}
                                />
                              ) : (
                                <div className="alert-box alert-amber">
                                  Code snippet unavailable for lines {sp.start_line}–{sp.end_line}.
                                </div>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Step 2: Question Tested */}
                    <div className="proof-step-card">
                      <div className="proof-step-header">
                        <span className="proof-step-num">2</span>
                        <strong>Question Tested</strong>
                        {chain.probe?.template_id && (
                          <span className="badge badge-neutral">
                            {chain.probe.template_id} · {chain.probe.question_type}
                          </span>
                        )}
                      </div>
                      <SafeMarkdown content={chain.probe?.prompt || matchedEvent?.question} />
                    </div>

                    {/* Step 3: Your Reasoning */}
                    <div className="proof-step-card">
                      <div className="proof-step-header">
                        <span className="proof-step-num">3</span>
                        <strong>Your Reasoning</strong>
                      </div>
                      <ReasoningExcerpt
                        text={chain.response?.response || matchedEvent?.answer || "—"}
                      />
                    </div>

                    {/* Step 4: Checks Passed vs. Missed */}
                    <div className="proof-step-card">
                      <div className="proof-step-header">
                        <span className="proof-step-num">4</span>
                        <strong>Checks Passed vs. Missed</strong>
                        {totalRubrics > 0 && (
                          <span className="badge badge-neutral">
                            {satisfiedCount} / {totalRubrics} Key Checks Passed
                          </span>
                        )}
                      </div>
                      {chain.rubrics.length === 0 ? (
                        <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                          No rubric invariants recorded
                        </span>
                      ) : (
                        <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                          {chain.rubrics.map((rub) => (
                            <div
                              key={rub.id}
                              style={{
                                display: "flex",
                                alignItems: "flex-start",
                                gap: "0.55rem",
                                padding: "0.45rem 0.65rem",
                                borderRadius: "7px",
                                background: "var(--bg-canvas)",
                                border: "1px solid var(--border-subtle)",
                              }}
                            >
                              <StatusBadge status={rub.status} />
                              <div style={{ fontSize: "0.86rem" }}>
                                <strong>{rub.criterion_id}</strong>
                                {rub.description && (
                                  <div style={{ marginTop: "0.18rem", color: "var(--text-secondary)" }}>
                                    <SafeMarkdown content={rub.description} />
                                  </div>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Step 5: Final Verdict & Recommended Next Step */}
                    <div className="proof-step-card">
                      <div className="proof-step-header">
                        <span className="proof-step-num">5</span>
                        <strong>Final Verdict &amp; Recommended Next Step</strong>
                        <StatusBadge status={chain.finding.evaluation_status} />
                      </div>
                      <div style={{ fontSize: "0.86rem", color: "var(--text-secondary)", display: "flex", flexWrap: "wrap", gap: "0.85rem" }}>
                        <span>
                          Evaluator confidence: <strong>{findingConfPct}%</strong>
                        </span>
                        <span>
                          Human review: <strong>{chain.finding.human_review_required ? "Required" : "Not required"}</strong>
                        </span>
                      </div>
                      {matchedEvent?.rationale && (
                        <div style={{ marginTop: "0.4rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
                          <SafeMarkdown content={matchedEvent.rationale} />
                        </div>
                      )}
                      {nextUntested && (
                        <div className="alert-box alert-info" style={{ marginTop: "0.65rem", display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.6rem" }}>
                          <span>
                            {verifiedConcept
                              ? `You verified '${verifiedConcept.concept}'. Try probing '${nextUntested.concept}' next — it hasn't been answered yet.`
                              : `Try probing '${nextUntested.concept}' next to complete coverage.`}
                          </span>
                          <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                            {onJumpToProbe && (
                              <button type="button" className="btn btn-primary" onClick={onJumpToProbe}>
                                Continue Logic Probe →
                              </button>
                            )}
                            {onJumpToAnalyzer && (
                              <button type="button" className="btn" onClick={onJumpToAnalyzer}>
                                Back to Code Analyzer
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {eventId && (
                    <div
                      style={{
                        marginTop: "0.95rem",
                        paddingTop: "0.75rem",
                        borderTop: "1px solid var(--border-subtle)",
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "0.75rem",
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                        <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                          Educator Review Status:
                        </span>
                        {reviewStatus ? (
                          <StatusBadge status={reviewStatus} />
                        ) : (
                          <span className="badge badge-neutral">
                            {chain.finding.human_review_required
                              ? "Awaiting Educator Review"
                              : "Unreviewed (Auto-Verified)"}
                          </span>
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
