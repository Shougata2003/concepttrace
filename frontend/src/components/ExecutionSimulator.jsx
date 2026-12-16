import { useEffect, useMemo, useState } from "react";

const LEGEND_ITEMS = [
  { label: "Function", color: "purple" },
  { label: "Condition True", color: "amber" },
  { label: "Condition False", color: "red" },
  { label: "Loop", color: "cyan" },
  { label: "Pointer", color: "emerald" },
  { label: "Variable", color: "blue" },
  { label: "Output", color: "green" },
];

function AnimatedLinkedListSvg({ nodes }) {
  if (!nodes || nodes.length === 0) {
    return null;
  }

  const spacing = 165;
  const width = Math.max(460, nodes.length * spacing + 40);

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
          marginBottom: "0.4rem",
        }}
      >
        Animated Pointer State Diagram
      </div>
      <svg
        role="img"
        aria-label={`Linked list state with ${nodes
          .map((n) => `${n.value}${n.pointers.length ? ` pointed by ${n.pointers.join(", ")}` : ""}`)
          .join(" -> ")}`}
        viewBox={`0 0 ${width} 140`}
        width="100%"
        height="140"
        style={{ display: "block" }}
      >
        <defs>
          <marker
            id="sim-ll-arrow"
            markerWidth="8"
            markerHeight="8"
            refX="6"
            refY="3"
            orient="auto"
          >
            <path d="M0,0 L0,6 L7,3 z" fill="#9ca3af" />
          </marker>
        </defs>

        {nodes.map((node, idx) => {
          const x = 28 + idx * spacing;
          const isNull = node.id === "null";
          const hasPtr = node.pointers && node.pointers.length > 0;
          const stroke = isNull ? "#f59e0b" : hasPtr ? "#10b981" : "#374151";

          return (
            <g key={node.id}>
              {hasPtr && (
                <g>
                  <text
                    x={x + 48}
                    y={24}
                    fill="#6ee7b7"
                    fontSize="12"
                    fontWeight="700"
                    textAnchor="middle"
                  >
                    {node.pointers.join(", ")}
                  </text>
                  <path
                    d={`M${x + 48} 30 L${x + 48} 48`}
                    stroke="#10b981"
                    strokeWidth="2"
                  />
                </g>
              )}

              <rect
                x={x}
                y={52}
                width={96}
                height={44}
                rx={8}
                fill="#111827"
                stroke={stroke}
                strokeWidth="2"
                strokeDasharray={isNull ? "5 3" : undefined}
              />
              <text
                x={x + 48}
                y={79}
                fill={isNull ? "#fcd34d" : "#e5e7eb"}
                fontSize="14"
                fontWeight="700"
                textAnchor="middle"
              >
                {isNull ? node.value : `[${node.value}]`}
              </text>

              {idx < nodes.length - 1 && (
                <line
                  x1={x + 96}
                  y1={74}
                  x2={x + spacing - 6}
                  y2={74}
                  stroke="#9ca3af"
                  strokeWidth="2"
                  markerEnd="url(#sim-ll-arrow)"
                />
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function ExecutionSimulator({ sourceCode, simulation }) {
  const [stepIndex, setStepIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  const steps = simulation?.steps || [];
  const totalSteps = steps.length;

  useEffect(() => {
    setStepIndex(0);
    setIsPlaying(false);
  }, [simulation]);

  useEffect(() => {
    if (!isPlaying || totalSteps === 0) {
      return undefined;
    }
    if (stepIndex >= totalSteps - 1) {
      setIsPlaying(false);
      return undefined;
    }
    const intervalMs = Math.round(900 / speed);
    const timer = window.setInterval(() => {
      setStepIndex((prev) => {
        if (prev >= totalSteps - 1) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [isPlaying, speed, stepIndex, totalSteps]);

  const codeLines = useMemo(() => (sourceCode || "").split("\n"), [sourceCode]);

  const activeStep = steps[stepIndex] || null;
  const prevStep = stepIndex > 0 ? steps[stepIndex - 1] : null;

  const visitedLines = useMemo(() => {
    const visited = new Set();
    for (let i = 0; i < stepIndex; i += 1) {
      if (steps[i]?.line_number) {
        visited.add(steps[i].line_number);
      }
    }
    return visited;
  }, [steps, stepIndex]);

  if (!simulation || totalSteps === 0) {
    return null;
  }

  const varEntries = Object.entries(activeStep?.variables || {});
  const prevVars = prevStep?.variables || {};

  return (
    <section className="panel" aria-labelledby="exec-sim-heading">
      <div className="panel-header">
        <div>
          <h2 id="exec-sim-heading" className="panel-title">
            Interactive Visual Process Simulator ({simulation.language?.toUpperCase()})
          </h2>
          <p style={{ margin: "0.2rem 0 0", fontSize: "0.8rem", color: "var(--text-secondary)" }}>
            Deterministic AST-walking trace · Zero arbitrary code execution · Step {stepIndex + 1} of {totalSteps}
            {simulation.truncated ? " (capped at 250 steps)" : ""}
          </p>
        </div>

        <div className="sim-legend" aria-label="Process type color legend">
          {LEGEND_ITEMS.map((item) => (
            <span key={item.label} className={`sim-chip sim-chip-${item.color}`}>
              {item.label}
            </span>
          ))}
        </div>
      </div>

      {/* Playback Controls */}
      <div className="sim-controls" style={{ marginBottom: "1rem" }}>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setIsPlaying(false);
            setStepIndex(0);
          }}
          disabled={stepIndex === 0 && !isPlaying}
        >
          Reset
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setIsPlaying(false);
            setStepIndex((i) => Math.max(0, i - 1));
          }}
          disabled={stepIndex === 0}
        >
          ◀ Prev Step
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            if (!isPlaying && stepIndex >= totalSteps - 1) {
              setStepIndex(0);
            }
            setIsPlaying((p) => !p);
          }}
        >
          {isPlaying ? "⏸ Pause" : "▶ Play"}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setIsPlaying(false);
            setStepIndex((i) => Math.min(totalSteps - 1, i + 1));
          }}
          disabled={stepIndex >= totalSteps - 1}
        >
          Next Step ▶
        </button>

        <div style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem", marginLeft: "0.35rem" }}>
          <span style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>Speed:</span>
          {[0.5, 1, 2].map((spd) => (
            <button
              key={spd}
              type="button"
              className={`btn ${speed === spd ? "btn-primary" : ""}`}
              style={{ padding: "0.25rem 0.5rem", fontSize: "0.76rem" }}
              onClick={() => setSpeed(spd)}
            >
              {spd}x
            </button>
          ))}
        </div>

        <div style={{ flex: 1, minWidth: "170px", display: "flex", alignItems: "center", gap: "0.6rem" }}>
          <label htmlFor="sim-step-scrubber" style={{ fontSize: "0.78rem", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
            Step {stepIndex + 1} of {totalSteps}
          </label>
          <input
            id="sim-step-scrubber"
            type="range"
            min={0}
            max={totalSteps - 1}
            value={stepIndex}
            onChange={(e) => {
              setIsPlaying(false);
              setStepIndex(Number(e.target.value));
            }}
            style={{ width: "100%" }}
          />
        </div>
      </div>

      {/* Live Narration Banner */}
      {activeStep && (
        <div
          className="alert-box alert-info"
          aria-live="polite"
          style={{ marginBottom: "1rem", display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}
        >
          <span className={`sim-chip sim-chip-${activeStep.color_token}`}>
            Line {activeStep.line_number} · {activeStep.process_label}
          </span>
          <span style={{ fontSize: "0.9rem", fontWeight: 600 }}>
            {activeStep.explanation}
          </span>
        </div>
      )}

      {/* Code Highlighter + Output/State Watch */}
      <div className="grid-2" style={{ marginBottom: "1rem" }}>
        <div className="diff-panel" aria-label="Step-by-step code highlighter">
          <div className="diff-header">Line-by-Line Execution Trace</div>
          {codeLines.map((line, idx) => {
            const lineNo = idx + 1;
            const isActive = activeStep?.line_number === lineNo;
            const isVisited = !isActive && visitedLines.has(lineNo);
            const lineCls = isActive
              ? `sim-line-active-${activeStep.color_token}`
              : isVisited
                ? "sim-line-visited"
                : "";
            return (
              <div key={`sim-ln-${lineNo}`} className={`diff-line ${lineCls}`}>
                <span className="diff-line-no">{lineNo}</span>
                <span>{line || " "}</span>
              </div>
            );
          })}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <div className="evidence-item">
            <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)", marginBottom: "0.4rem" }}>
              Program Output Console (stdout)
            </div>
            <pre className="stdout-terminal" aria-live="polite">
              {activeStep?.stdout_snapshot || "(no output yet at this step)"}
            </pre>
            <div style={{ marginTop: "0.4rem", fontSize: "0.76rem", color: "var(--text-muted)" }}>
              Final output: <code>{JSON.stringify(simulation.final_output)}</code>
            </div>
          </div>

          <div className="evidence-item">
            <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)", marginBottom: "0.4rem" }}>
              Call Stack
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.3rem" }}>
              {(activeStep?.call_stack || []).map((frame, i) => (
                <code
                  key={`${frame}-${i}`}
                  style={{
                    padding: "0.28rem 0.5rem",
                    borderRadius: "5px",
                    background: "var(--bg-panel-alt)",
                    border: "1px solid var(--border-subtle)",
                    fontSize: "0.78rem",
                  }}
                >
                  {frame}
                </code>
              ))}
            </div>
          </div>

          <div className="evidence-item">
            <div style={{ fontSize: "0.8rem", fontWeight: 700, color: "var(--text-secondary)", marginBottom: "0.4rem" }}>
              Live Variable Watch
            </div>
            {varEntries.length === 0 ? (
              <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                No local variables in scope yet.
              </span>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Variable</th>
                    <th>Value</th>
                  </tr>
                </thead>
                <tbody>
                  {varEntries.map(([name, val]) => {
                    const changed = prevStep !== null && prevVars[name] !== val;
                    return (
                      <tr key={name} className={changed ? "var-changed" : undefined}>
                        <td>
                          <code>{name}</code>
                        </td>
                        <td>
                          <code>{val}</code>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>

      {activeStep?.linked_list_nodes?.length > 0 && (
        <AnimatedLinkedListSvg nodes={activeStep.linked_list_nodes} />
      )}
    </section>
  );
}
