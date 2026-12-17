import { useEffect, useMemo, useState } from "react";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";
import CodeEditor from "./CodeEditor.jsx";
import StatusBadge from "./StatusBadge.jsx";

const COLOR_HEX_MAP = {
  purple: { bg: "rgba(168, 85, 247, 0.26)", text: "#f3e8ff" },
  amber: { bg: "rgba(245, 158, 11, 0.28)", text: "#fef3c7" },
  red: { bg: "rgba(239, 68, 68, 0.28)", text: "#fee2e2" },
  cyan: { bg: "rgba(6, 182, 212, 0.28)", text: "#cffafe" },
  emerald: { bg: "rgba(16, 185, 129, 0.28)", text: "#d1fae5" },
  blue: { bg: "rgba(59, 130, 246, 0.28)", text: "#dbeafe" },
  green: { bg: "rgba(34, 197, 94, 0.28)", text: "#dcfce7" },
  pink: { bg: "rgba(236, 72, 153, 0.28)", text: "#fce7f3" },
};

function shortBlockTag(step) {
  if (step.process_type === "PREPROCESSOR") {
    return "Inc";
  }
  if (step.process_type === "DECLARE") {
    return "Decl";
  }
  if (step.process_type === "INPUT_READ") {
    return "Input";
  }
  if (step.process_type === "STEP_ERROR") {
    return "Err";
  }
  const map = {
    INITIALIZE: "Init",
    FUNCTION_CALL: "Call",
    RECURSIVE_CALL: "Recur",
    CONDITION_EVAL: step.condition_result === "FALSE" ? "Cond F" : "Cond T",
    BODY_EXECUTE:
      step.process_type === "POINTER_ADVANCE"
        ? "Ptr"
        : step.process_type === "CONSOLE_OUTPUT"
          ? "Print"
          : "Body",
    LOOP_BACK: "Back",
    RETURN: "Ret",
    TERMINATE: "End",
  };
  return map[step.flow_phase] || step.process_label;
}

function inlineGutterTag(step) {
  if (!step) {
    return null;
  }
  if (step.flow_badge) {
    return step.flow_badge;
  }
  const map = {
    PREPROCESSOR: "INC",
    DECLARE: "DECL",
    INPUT_READ: "INPUT",
    CONSOLE_OUTPUT: "PRINT",
    POINTER_ADVANCE: "PTR",
    STEP_ERROR: "ERR",
  };
  if (map[step.process_type]) {
    return map[step.process_type];
  }
  const phaseMap = {
    INITIALIZE: "INIT",
    CONDITION_EVAL: step.condition_result === "FALSE" ? "SKIP" : "COND",
    LOOP_BACK: "BACK",
    RECURSIVE_CALL: "RECUR",
    RETURN: "RET",
    TERMINATE: "END",
  };
  return phaseMap[step.flow_phase] || null;
}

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
          fontSize: "0.84rem",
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

export function CodeStructureSummary({ report }) {
  if (!report) {
    return null;
  }

  return (
    <div className="evidence-item" aria-label="Code Structure Report">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.5rem",
          flexWrap: "wrap",
          marginBottom: "0.6rem",
        }}
      >
        <strong style={{ fontSize: "0.92rem" }}>Code Structure Summary</strong>
        <StatusBadge status="COUNTERFACTUAL" labelOverride={report.topic_classification} />
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(165px, 1fr))",
          gap: "0.55rem",
          fontSize: "0.84rem",
        }}
      >
        <div
          style={{
            padding: "0.5rem",
            borderRadius: "6px",
            background: "var(--bg-panel-alt)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ color: "var(--text-muted)", fontWeight: 700 }}>
            Declarations / Inits ({report.initializations?.length || 0})
          </div>
          {(report.initializations || []).slice(0, 4).map((init, i) => (
            <div key={i}>
              L{init.line}: {init.variables.join(", ")}
              {init.status ? ` (${init.status})` : ""}
            </div>
          ))}
        </div>

        <div
          style={{
            padding: "0.5rem",
            borderRadius: "6px",
            background: "var(--bg-panel-alt)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ color: "var(--text-muted)", fontWeight: 700 }}>
            Inputs &amp; Outputs ({(report.inputs?.length || 0) + (report.outputs?.length || 0)})
          </div>
          {(report.inputs || []).slice(0, 2).map((inp, i) => (
            <div key={`in-${i}`}>
              L{inp.line}: {inp.kind} ({(inp.variables || []).join(", ")})
            </div>
          ))}
          {(report.outputs || []).slice(0, 2).map((out, i) => (
            <div key={`out-${i}`}>L{out.line}: {out.kind}</div>
          ))}
        </div>

        <div
          style={{
            padding: "0.5rem",
            borderRadius: "6px",
            background: "var(--bg-panel-alt)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ color: "var(--text-muted)", fontWeight: 700 }}>
            Functions ({report.functions?.length || 0})
          </div>
          {(report.functions || []).slice(0, 3).map((fn, i) => (
            <div key={i}>
              {fn.name}() · L{fn.start_line}–L{fn.end_line}
            </div>
          ))}
        </div>

        <div
          style={{
            padding: "0.5rem",
            borderRadius: "6px",
            background: "var(--bg-panel-alt)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ color: "var(--text-muted)", fontWeight: 700 }}>
            Loops &amp; Branches ({(report.loops?.length || 0) + (report.conditions?.length || 0)})
          </div>
          {(report.loops || []).slice(0, 2).map((lp, i) => (
            <div key={`lp-${i}`}>
              {lp.loop_type} · L{lp.start_line}–L{lp.end_line}
            </div>
          ))}
          {(report.conditions || []).slice(0, 2).map((c, i) => (
            <div key={`c-${i}`}>
              if ({c.expression}) · L{c.start_line}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default function ExecutionSimulator({
  sourceCode,
  language = "python",
  stdinInput = "",
  onStdinInputChange,
  onSourceCodeChange,
  onLanguageChange,
  onRunSimulation,
  simLoading = false,
  simulation,
  issues = [],
  evidence = [],
}) {
  const steps = simulation?.steps || [];
  const totalSteps = steps.length;
  const [editMode, setEditMode] = useState(totalSteps === 0);
  const [stepIndex, setStepIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  useEffect(() => {
    setStepIndex(0);
    setIsPlaying(false);
    if ((simulation?.steps?.length || 0) > 0) {
      setEditMode(false);
    }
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
  const tokenLines = useMemo(
    () => tokenizeCodeLines(sourceCode, simulation?.language || language),
    [sourceCode, simulation?.language, language]
  );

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

  const progressPct =
    totalSteps > 1 ? Math.round((stepIndex / (totalSteps - 1)) * 100) : totalSteps === 1 ? 100 : 0;
  const isCompleted = totalSteps > 0 && stepIndex >= totalSteps - 1;
  const varEntries = Object.entries(activeStep?.variables || {});
  const prevVars = prevStep?.variables || {};
  const changedSet = new Set(activeStep?.changed_variables || []);
  const activeTag = inlineGutterTag(activeStep);

  const needsInputNotice =
    Boolean(simulation?.needs_input) && !(simulation?.stdin_used || "").trim();
  const promptText = (simulation?.input_prompts || []).join(", ") || "program inputs";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.15rem" }}>
      {/* Top Card — Live Execution Control */}
      <section className="panel" aria-labelledby="live-exec-control-heading">
        <div className="panel-header">
          <div>
            <h2 id="live-exec-control-heading" className="panel-title">
              Live Execution Control
            </h2>
            <p style={{ margin: "0.2rem 0 0", fontSize: "0.88rem", color: "var(--text-secondary)" }}>
              Monitor, edit, provide optional stdin, and step through execution ({(simulation?.language || language).toUpperCase()})
            </p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            <button
              type="button"
              className={`btn ${editMode ? "btn-primary" : ""}`}
              onClick={() => {
                setIsPlaying(false);
                setEditMode((v) => !v);
              }}
            >
              {editMode ? "View Execution Spotlight" : "Edit / Paste Code"}
            </button>
            <button
              type="button"
              className="btn btn-amber"
              disabled={simLoading || !sourceCode?.trim()}
              onClick={() => onRunSimulation?.()}
            >
              {simLoading ? "Simulating..." : "Run / Re-Simulate"}
            </button>
            {totalSteps > 0 && (
              <StatusBadge
                status={isPlaying ? "FOLLOWUP_TRACE" : isCompleted ? "CONFIRMED" : "COUNTERFACTUAL"}
                labelOverride={isPlaying ? "RUNNING" : isCompleted ? "COMPLETED" : "READY"}
              />
            )}
          </div>
        </div>

        {/* Optional Program Input (stdin) Bar */}
        <div className="stdin-bar" style={{ marginBottom: "0.9rem" }}>
          <label
            htmlFor="sim-stdin-input"
            style={{ fontSize: "0.84rem", fontWeight: 700, color: "var(--text-secondary)" }}
          >
            Program Input (stdin) — Optional:
          </label>
          <input
            id="sim-stdin-input"
            type="text"
            className="input-field"
            style={{ flex: 1, minWidth: "220px" }}
            value={stdinInput}
            onChange={(e) => onStdinInputChange?.(e.target.value)}
            placeholder="Optional input values (e.g., 5 7 for scanf / cin / input)"
          />
          <button
            type="button"
            className="btn btn-primary"
            disabled={simLoading || !sourceCode?.trim()}
            onClick={() => onRunSimulation?.()}
          >
            Run With Input
          </button>
          <button
            type="button"
            className="btn"
            disabled={!stdinInput || simLoading}
            onClick={() => {
              onStdinInputChange?.("");
              if (sourceCode?.trim()) {
                onRunSimulation?.("");
              }
            }}
          >
            Clear Input
          </button>
        </div>

        {totalSteps > 0 && (
          <>
            <div className="kpi-grid" style={{ marginBottom: "0.9rem" }}>
              <div className="kpi-card">
                <div className="kpi-label">SIMULATION STEP</div>
                <div className="kpi-value">
                  {stepIndex + 1} / {totalSteps}
                </div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">ACTIVE LINE &amp; PHASE</div>
                <div className="kpi-value" style={{ fontSize: "0.98rem" }}>
                  Line {activeStep?.line_number} • {activeStep?.whats_happening || activeStep?.process_label}
                </div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">EXECUTION PROGRESS</div>
                <div className="kpi-value">{progressPct}%</div>
              </div>
            </div>

            <div
              className="progress-track"
              style={{ marginBottom: "0.9rem" }}
              aria-label={`Execution progress ${progressPct}%`}
            >
              <div className="progress-fill" style={{ width: `${progressPct}%` }} />
            </div>

            <div className="sim-controls" style={{ justifyContent: "space-between" }}>
              <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setEditMode(false);
                    if (!isPlaying && isCompleted) {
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
                    setEditMode(false);
                    setStepIndex((i) => Math.max(0, i - 1));
                  }}
                  disabled={stepIndex === 0}
                >
                  ◀ Prev
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setIsPlaying(false);
                    setEditMode(false);
                    setStepIndex((i) => Math.min(totalSteps - 1, i + 1));
                  }}
                  disabled={isCompleted}
                >
                  Next Step →
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setIsPlaying(false);
                    setStepIndex(0);
                  }}
                  disabled={stepIndex === 0 && !isPlaying}
                >
                  ↺ Restart
                </button>
              </div>

              <div style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
                <label
                  htmlFor="sim-speed-select"
                  style={{ fontSize: "0.84rem", color: "var(--text-secondary)", fontWeight: 600 }}
                >
                  Speed:
                </label>
                <select
                  id="sim-speed-select"
                  className="input-field"
                  value={speed}
                  onChange={(e) => setSpeed(Number(e.target.value))}
                >
                  <option value={0.5}>0.5x</option>
                  <option value={1}>1x</option>
                  <option value={2}>2x</option>
                </select>
              </div>
            </div>
          </>
        )}
      </section>

      {/* Editable Code Mode directly inside Simulator */}
      {(editMode || totalSteps === 0) && (
        <CodeEditor
          language={language}
          onLanguageChange={onLanguageChange}
          sourceCode={sourceCode}
          onChange={onSourceCodeChange}
          evidence={evidence}
          issues={issues}
        />
      )}

      {/* Middle Card — Execution Flow Timeline (Gantt-Style Block Chart) */}
      {totalSteps > 0 && (
        <section className="panel" aria-labelledby="gantt-timeline-heading">
          <div className="panel-header">
            <div>
              <h2 id="gantt-timeline-heading" className="panel-title">
                Execution Flow Timeline
              </h2>
              <p style={{ margin: "0.2rem 0 0", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
                Visual representation of step-by-step execution flow (click any step to inspect)
              </p>
            </div>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
              {activeStep?.loop_state && (
                <span className="loop-tracker-pill">
                  Iteration #{activeStep.loop_state.iteration} · {activeStep.loop_state.status.replace("_", " ")}
                </span>
              )}
              <StatusBadge
                status={isCompleted ? "CONFIRMED" : "COUNTERFACTUAL"}
                labelOverride={isCompleted ? "Simulation completed" : `Step ${stepIndex + 1} active`}
              />
            </div>
          </div>

          <div className="gantt-scroll">
            <div className="gantt-track" role="list" aria-label="Step-by-step execution blocks">
              {steps.map((step, idx) => {
                const palette = COLOR_HEX_MAP[step.color_token] || COLOR_HEX_MAP.blue;
                const isActive = idx === stepIndex;
                const isFuture = idx > stepIndex;
                return (
                  <button
                    key={step.step_number}
                    type="button"
                    role="listitem"
                    className={`gantt-block ${isActive ? "gantt-block-active" : ""} ${
                      isFuture ? "gantt-block-future" : ""
                    }`}
                    style={{ background: palette.bg, color: palette.text }}
                    onClick={() => {
                      setIsPlaying(false);
                      setEditMode(false);
                      setStepIndex(idx);
                    }}
                    title={`Step ${step.step_number} (Line ${step.line_number}): ${step.whats_happening || step.explanation}`}
                  >
                    <span>S{step.step_number}: {shortBlockTag(step)}</span>
                    <span style={{ opacity: 0.85, fontSize: "0.68rem" }}>L{step.line_number}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {activeStep && (
            <div
              className="beginner-explainer"
              style={{ marginTop: "0.9rem" }}
              aria-live="polite"
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: "0.5rem",
                }}
              >
                <strong style={{ fontSize: "0.96rem", color: "#f8fafc" }}>
                  Step {activeStep.step_number} (Line {activeStep.line_number}): {activeStep.whats_happening}
                </strong>
                {activeStep.condition_expression && (
                  <StatusBadge
                    status={activeStep.condition_result === "TRUE" ? "FOLLOWUP_TRACE" : "MISSES"}
                    labelOverride={`Condition: ${activeStep.condition_expression} → ${activeStep.condition_result}`}
                  />
                )}
              </div>

              <div className="beginner-explainer-row">
                <strong style={{ fontSize: "0.82rem", color: "#7dd3fc" }}>
                  What happens on this line:
                </strong>
                <span>{activeStep.beginner_note || activeStep.explanation}</span>
              </div>

              <div className="beginner-explainer-row">
                <strong style={{ fontSize: "0.82rem", color: "#cbd5e1" }}>
                  Not happening / skipped right now:
                </strong>
                <span style={{ color: "var(--text-secondary)" }}>
                  {activeStep.whats_not_happening}
                </span>
              </div>

              {activeStep.step_error && (
                <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.25rem" }}>
                  <strong>{activeStep.step_error.title}:</strong> {activeStep.step_error.message}
                  <div style={{ marginTop: "0.25rem", color: "#fde68a" }}>
                    <strong>Fix hint:</strong> {activeStep.step_error.fix_hint}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Bottom Split View — Synchronized Code Spotlight + State & Output Console */}
      {totalSteps > 0 && !editMode && (
        <div className="grid-2">
          <section className="diff-panel" aria-label="Synchronized code spotlight">
            <div className="diff-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>Synchronized Code Spotlight</span>
              <button
                type="button"
                className="btn"
                style={{ padding: "0.2rem 0.55rem", fontSize: "0.75rem" }}
                onClick={() => {
                  setIsPlaying(false);
                  setEditMode(true);
                }}
              >
                Edit Code
              </button>
            </div>
            {codeLines.map((line, idx) => {
              const lineNo = idx + 1;
              const lineTokens = tokenLines[idx] || [];
              const isActive = activeStep?.line_number === lineNo;
              const isVisited = !isActive && visitedLines.has(lineNo);
              const lineCls = isActive
                ? `sim-line-active-${activeStep.color_token}`
                : isVisited
                  ? "sim-line-visited"
                  : "";
              return (
                <div key={`spot-ln-${lineNo}`} className={`diff-line ${lineCls}`}>
                  <span className="diff-line-no">{lineNo}</span>
                  <span>
                    {lineTokens.length > 0
                      ? lineTokens.map((tok, tIdx) => (
                          <span key={tIdx} className={`tok-${tok.type}`}>
                            {tok.text}
                          </span>
                        ))
                      : line || " "}
                    {isActive && activeTag && (
                      <span
                        className="gutter-flow-tag"
                        style={{
                          background: (COLOR_HEX_MAP[activeStep.color_token] || COLOR_HEX_MAP.blue).bg,
                          color: (COLOR_HEX_MAP[activeStep.color_token] || COLOR_HEX_MAP.blue).text,
                        }}
                      >
                        {activeTag}
                      </span>
                    )}
                  </span>
                </div>
              );
            })}
          </section>

          <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="evidence-item">
              <div
                style={{
                  fontSize: "0.86rem",
                  fontWeight: 700,
                  color: "var(--text-secondary)",
                  marginBottom: "0.4rem",
                }}
              >
                Program Output (stdout)
              </div>
              {needsInputNotice && (
                <div
                  className="alert-box alert-amber"
                  role="status"
                  style={{ marginBottom: "0.55rem", fontSize: "0.84rem" }}
                >
                  This program waits for input ({promptText}). Enter values like <code>5 7</code> in{" "}
                  <strong>Program Input (stdin)</strong> above and click <strong>Run With Input</strong>{" "}
                  to compute the exact output.
                </div>
              )}
              <pre className="stdout-terminal" aria-live="polite">
                {activeStep?.stdout_snapshot || "(no output yet at this step)"}
              </pre>
              <div style={{ marginTop: "0.4rem", fontSize: "0.8rem", color: "var(--text-muted)" }}>
                Final output: <code>{JSON.stringify(simulation.final_output)}</code>
              </div>
            </div>

            <div className="evidence-item">
              <div
                style={{
                  fontSize: "0.86rem",
                  fontWeight: 700,
                  color: "var(--text-secondary)",
                  marginBottom: "0.4rem",
                }}
              >
                Live Variables &amp; Call Stack
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginBottom: "0.55rem" }}>
                {(activeStep?.call_stack || []).map((frame, i) => (
                  <code
                    key={`${frame}-${i}`}
                    style={{
                      padding: "0.22rem 0.45rem",
                      borderRadius: "5px",
                      background: "var(--bg-panel-alt)",
                      border: "1px solid var(--border-subtle)",
                      fontSize: "0.8rem",
                    }}
                  >
                    {frame}
                  </code>
                ))}
              </div>

              {varEntries.length === 0 ? (
                <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                  No local variables declared yet.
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
                      const changed =
                        changedSet.has(name) || (prevStep !== null && prevVars[name] !== val);
                      return (
                        <tr key={name} className={changed ? "var-changed" : undefined}>
                          <td>
                            <code>{name}</code>
                            {changed && <span className="updated-pill">UPDATED</span>}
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

            {activeStep?.linked_list_nodes?.length > 0 && (
              <AnimatedLinkedListSvg nodes={activeStep.linked_list_nodes} />
            )}

            <CodeStructureSummary report={simulation.code_structure_report} />
          </div>
        </div>
      )}
    </div>
  );
}
