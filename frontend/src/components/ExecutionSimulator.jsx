import { useEffect, useMemo, useRef, useState } from "react";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";
import CodeEditor from "./CodeEditor.jsx";
import StatusBadge from "./StatusBadge.jsx";

function formatJsxValue(val) {
  if (val === undefined || val === null) {
    return "";
  }
  if (typeof val === "object") {
    try {
      return JSON.stringify(val);
    } catch {
      return String(val);
    }
  }
  return String(val);
}

function renderFormattedNote(text) {
  if (text === undefined || text === null || text === "") {
    return null;
  }
  const safeText = formatJsxValue(text);
  const parts = safeText.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code key={idx} className="inline-code-pill">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function shortBlockTag(step) {
  if (step?.timeline_tag) {
    return formatJsxValue(step.timeline_tag);
  }
  if (step?.process_type === "PREPROCESSOR") {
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

function frameClassName(state) {
  if (state === "base_case") {
    return "call-frame-card call-frame-base";
  }
  if (state === "returning") {
    return "call-frame-card call-frame-returning";
  }
  if (state === "active") {
    return "call-frame-card call-frame-active";
  }
  return "call-frame-card call-frame-waiting";
}

function frameStateBadge(state) {
  if (state === "base_case") {
    return "base case";
  }
  if (state === "returning") {
    return "returning";
  }
  if (state === "active") {
    return "active";
  }
  return null;
}

function AnimatedLinkedListSvg({ nodes }) {
  if (!nodes || nodes.length === 0) {
    return null;
  }

  const spacing = 165;
  const width = Math.max(460, nodes.length * spacing + 40);

  return (
    <div className="evidence-item">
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
          const stroke = isNull ? "#f59e0b" : hasPtr ? "#10b981" : "#64748b";

          return (
            <g key={node.id}>
              {hasPtr && (
                <g>
                  <text
                    x={x + 48}
                    y={24}
                    fill="#10b981"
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
                fill="var(--bg-panel)"
                stroke={stroke}
                strokeWidth="2"
                strokeDasharray={isNull ? "5 3" : undefined}
              />
              <text
                x={x + 48}
                y={79}
                fill={isNull ? "#f59e0b" : "var(--text-primary)"}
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

function parseArrayDisplayItems(valStr) {
  if (typeof valStr !== "string") {
    return null;
  }
  const trimmed = valStr.trim();
  if (!trimmed.startsWith("[") || !trimmed.endsWith("]")) {
    return null;
  }
  const inner = trimmed.slice(1, -1).trim();
  if (!inner) {
    return [];
  }
  // Keep nested matrices / strings simple: only render chips for flat primitive lists up to 16 items.
  if (inner.includes("[") || inner.includes("{")) {
    return null;
  }
  const parts = inner.split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length === 0 || parts.length > 16) {
    return null;
  }
  return parts;
}

export function CodeStructureSummary({ report }) {
  const [showAll, setShowAll] = useState(false);

  if (!report || typeof report !== "object") {
    return null;
  }

  const inits = Array.isArray(report.initializations) ? report.initializations : [];
  const inputs = Array.isArray(report.inputs) ? report.inputs : [];
  const outputs = Array.isArray(report.outputs) ? report.outputs : [];
  const funcs = Array.isArray(report.functions) ? report.functions : [];
  const loops = Array.isArray(report.loops) ? report.loops : [];
  const conditions = Array.isArray(report.conditions) ? report.conditions : [];
  const hasMoreItems =
    inits.length > 5 ||
    inputs.length + outputs.length > 5 ||
    funcs.length > 5 ||
    loops.length + conditions.length > 5;
  const visibleInits = showAll ? inits : inits.slice(0, 5);
  const visibleInputs = showAll ? inputs : inputs.slice(0, 3);
  const visibleOutputs = showAll ? outputs : outputs.slice(0, 3);
  const visibleFuncs = showAll ? funcs : funcs.slice(0, 5);
  const visibleLoops = showAll ? loops : loops.slice(0, 3);
  const visibleConditions = showAll ? conditions : conditions.slice(0, 3);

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
        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
          {hasMoreItems && (
            <button
              type="button"
              className="btn btn-secondary"
              style={{ padding: "0.2rem 0.55rem", fontSize: "0.75rem" }}
              onClick={() => setShowAll((prev) => !prev)}
            >
              {showAll ? "Show compact" : "Show all items"}
            </button>
          )}
          <StatusBadge
            status="COUNTERFACTUAL"
            labelOverride={
              formatJsxValue(report.detected_topic || report.topic_classification) || "Code Analysis"
            }
          />
        </div>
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
            Declarations / Inits ({inits.length})
          </div>
          {visibleInits.map((init, i) => {
            const vars = Array.isArray(init?.variables) ? init.variables.join(", ") : formatJsxValue(init?.variables);
            return (
              <div key={i}>
                L{init?.line ?? "?"}: {vars}
                {init?.status ? ` (${formatJsxValue(init.status)})` : ""}
              </div>
            );
          })}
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
            Inputs &amp; Outputs ({inputs.length + outputs.length})
          </div>
          {visibleInputs.map((inp, i) => (
            <div key={`in-${i}`}>
              L{inp?.line ?? "?"}: {formatJsxValue(inp?.kind)} (
              {Array.isArray(inp?.variables) ? inp.variables.join(", ") : formatJsxValue(inp?.variables)})
            </div>
          ))}
          {visibleOutputs.map((out, i) => (
            <div key={`out-${i}`}>
              L{out?.line ?? "?"}: {formatJsxValue(out?.kind)}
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
            Functions ({funcs.length})
          </div>
          {visibleFuncs.map((fn, i) => (
            <div key={i}>
              {formatJsxValue(fn?.name)}() · L{fn?.start_line ?? "?"}–L{fn?.end_line ?? "?"}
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
            Loops &amp; Branches ({loops.length + conditions.length})
          </div>
          {visibleLoops.map((lp, i) => (
            <div key={`lp-${i}`}>
              {formatJsxValue(lp?.loop_type)} · L{lp?.start_line ?? "?"}–L{lp?.end_line ?? "?"}
            </div>
          ))}
          {visibleConditions.map((c, i) => (
            <div key={`c-${i}`}>
              if ({formatJsxValue(c?.expression)}) · L{c?.start_line ?? "?"}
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
  onJumpToOptimize,
  onJumpToProbe,
  hasPreparedProbe = false,
}) {
  const activeLang = String(simulation?.language || language || "python").toLowerCase();
  const isStaticOnly =
    activeLang !== "python" ||
    simulation?.status === "static_only" ||
    simulation?.execution_supported === false;
  const steps = Array.isArray(simulation?.steps) ? simulation.steps : [];
  const totalSteps = isStaticOnly ? 0 : steps.length;
  const [editMode, setEditMode] = useState(totalSteps === 0);
  const [stepIndex, setStepIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const codeBodyRef = useRef(null);

  const safeStepIndex = totalSteps > 0 ? Math.min(Math.max(0, stepIndex), totalSteps - 1) : 0;

  useEffect(() => {
    if (editMode || !codeBodyRef.current) {
      return;
    }
    const container = codeBodyRef.current;
    const activeEl = container.querySelector(".sim-code-line-active");
    if (activeEl) {
      const targetTop =
        activeEl.offsetTop - container.clientHeight / 2 + activeEl.clientHeight / 2;
      container.scrollTop = Math.max(0, targetTop);
    }
  }, [safeStepIndex, editMode, totalSteps]);

  useEffect(() => {
    setStepIndex(0);
    setIsPlaying(false);
    if ((Array.isArray(simulation?.steps) ? simulation.steps.length : 0) > 0) {
      setEditMode(false);
    }
  }, [simulation]);

  useEffect(() => {
    if (!isPlaying || totalSteps === 0) {
      return undefined;
    }
    if (safeStepIndex >= totalSteps - 1) {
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
  }, [isPlaying, speed, safeStepIndex, totalSteps]);

  const codeLines = useMemo(() => String(sourceCode || "").split("\n"), [sourceCode]);
  const tokenLines = useMemo(
    () => tokenizeCodeLines(sourceCode, simulation?.language || language),
    [sourceCode, simulation?.language, language]
  );

  const activeStep = totalSteps > 0 ? steps[safeStepIndex] || null : null;
  const prevStep = safeStepIndex > 0 ? steps[safeStepIndex - 1] || null : null;

  const visitedLines = useMemo(() => {
    const visited = new Set();
    for (let i = 0; i < safeStepIndex; i += 1) {
      if (steps[i]?.line_number) {
        visited.add(steps[i].line_number);
      }
    }
    return visited;
  }, [steps, safeStepIndex]);

  const isCompleted = totalSteps > 0 && safeStepIndex >= totalSteps - 1;
  const activeVars =
    activeStep?.variables && typeof activeStep.variables === "object" && !Array.isArray(activeStep.variables)
      ? activeStep.variables
      : {};
  const prevVars =
    prevStep?.variables && typeof prevStep.variables === "object" && !Array.isArray(prevStep.variables)
      ? prevStep.variables
      : {};
  const varEntries = Object.entries(activeVars);
  const changedSet = new Set(Array.isArray(activeStep?.changed_variables) ? activeStep.changed_variables : []);
  const callFrames = Array.isArray(activeStep?.call_frames) ? activeStep.call_frames : [];
  const callStackList = Array.isArray(activeStep?.call_stack) ? activeStep.call_stack : [];
  const linkedListNodes = Array.isArray(activeStep?.linked_list_nodes) ? activeStep.linked_list_nodes : [];

  const needsInputNotice =
    Boolean(simulation?.needs_input) && !String(simulation?.stdin_used || "").trim();
  const inputPromptsList = Array.isArray(simulation?.input_prompts) ? simulation.input_prompts : [];
  const promptText = inputPromptsList.map((p) => formatJsxValue(p)).join(", ") || "program inputs";

  const currentStdout = activeStep?.stdout_snapshot ? String(activeStep.stdout_snapshot) : "";
  const prevStdout = prevStep?.stdout_snapshot ? String(prevStep.stdout_snapshot) : "";
  const stdoutUpdated = Boolean(activeStep) && currentStdout !== prevStdout && currentStdout.length > 0;
  const errorsList = Array.isArray(simulation?.errors_and_hints) ? simulation.errors_and_hints : [];
  const firstIssueLine =
    errorsList.length > 0
      ? Math.min(...errorsList.map((e) => Number(e?.line_number) || 999999))
      : null;
  const firstErrorStepIdx = steps.findIndex((s) => s?.process_type === "STEP_ERROR");
  const issueReached =
    activeStep?.process_type === "STEP_ERROR" ||
    isCompleted ||
    (firstErrorStepIdx >= 0 && safeStepIndex >= firstErrorStepIdx);
  const hasAnyIssue = Boolean(simulation?.partial_trace) || errorsList.length > 0;
  const hasTraceIssue =
    activeStep?.process_type === "STEP_ERROR" || (issueReached && hasAnyIssue);
  const hasIssueAhead = !hasTraceIssue && hasAnyIssue;

  const handlePrimaryNextOrRestart = () => {
    setIsPlaying(false);
    setEditMode(false);
    if (isCompleted) {
      setStepIndex(0);
    } else {
      setStepIndex((i) => Math.min(totalSteps - 1, i + 1));
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.15rem" }}>
      {/* Primary Above-the-Fold Two-Column Simulator Card */}
      <section className="panel" aria-labelledby="stepper-main-heading">
        <div className="panel-header">
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <h2 id="stepper-main-heading" className="panel-title">
              Step-by-Step Execution
            </h2>
            <StatusBadge
              status="COUNTERFACTUAL"
              labelOverride={(simulation?.language || language).toUpperCase()}
            />
            {(simulation?.code_structure_report?.detected_topic ||
              simulation?.code_structure_report?.topic_classification) && (
              <StatusBadge
                status="CONFIRMED"
                labelOverride={
                  simulation.code_structure_report.detected_topic ||
                  simulation.code_structure_report.topic_classification
                }
              />
            )}
          </div>

          <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
            {!isStaticOnly && (
              <button
                type="button"
                className={`btn ${editMode ? "btn-primary" : ""}`}
                onClick={() => {
                  setIsPlaying(false);
                  setEditMode((v) => !v);
                }}
              >
                {editMode ? "View Two-Column Trace" : "Edit / Paste Code"}
              </button>
            )}
            <button
              type="button"
              className="btn btn-amber"
              disabled={simLoading || !sourceCode?.trim()}
              onClick={() => onRunSimulation?.()}
            >
              {simLoading
                ? (isStaticOnly ? "Checking..." : "Simulating...")
                : (isStaticOnly ? "Run Static Check" : "Run / Re-Simulate")}
            </button>
          </div>
        </div>

        {isStaticOnly ? (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.95rem" }}>
            <div className="alert-box alert-info" role="status" style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <strong>Static Analysis Mode ({activeLang.toUpperCase()})</strong>
                <StatusBadge status="COUNTERFACTUAL" labelOverride="Static Analysis Only" />
              </div>
              <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--text-secondary)", lineHeight: 1.55 }}>
                {simulation?.status_message ||
                  `Static syntax diagnostics, Topic/DSA classification, Big-O complexity estimates, optimization suggestions, Logic Probes, and 5-step Evidence Proof reports are available for ${activeLang.toUpperCase()}. Live line-by-line execution and console output tracing are scoped to Python.`}
              </p>
              <div style={{ display: "flex", gap: "0.55rem", flexWrap: "wrap" }}>
                {onJumpToOptimize && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={onJumpToOptimize}
                  >
                    View Optimize &amp; Big-O →
                  </button>
                )}
                {onJumpToProbe && (
                  <button
                    type="button"
                    className="btn"
                    onClick={onJumpToProbe}
                  >
                    {hasPreparedProbe ? "Start Logic Probe →" : "Open Code Studio & Analyze →"}
                  </button>
                )}
              </div>
            </div>

            {simulation?.code_structure_report && (
              <CodeStructureSummary report={simulation.code_structure_report} />
            )}

            {sourceCode?.trim() && (
              <div className="sim-pane" aria-label="Static Code Preview">
                <div className="sim-pane-header">
                  <span>Source Preview ({activeLang.toUpperCase()})</span>
                  <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                    {codeLines.length} lines · Read-only static parse
                  </span>
                </div>
                <div className="sim-code-body">
                  {codeLines.map((line, idx) => {
                    const lineNo = idx + 1;
                    const lineTokens = tokenLines[idx] || [];
                    return (
                      <div key={lineNo} className="sim-code-line">
                        <span className="diff-line-no">{lineNo}</span>
                        <span>
                          {lineTokens.length > 0
                            ? lineTokens.map((tok, ti) => (
                                <span key={ti} className={`tok-${tok.type}`}>
                                  {tok.text}
                                </span>
                              ))
                            : line || " "}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        ) : (editMode || totalSteps === 0) ? (
          <CodeEditor
            language={language}
            onLanguageChange={onLanguageChange}
            sourceCode={sourceCode}
            onChange={onSourceCodeChange}
            evidence={evidence}
            issues={issues}
          />
        ) : (
          <>
            <div className="sim-two-col">
              {/* Left Column: Code */}
              <div className="sim-pane" aria-label="Code pane">
                <div className="sim-pane-header">
                  <span>Code</span>
                  {activeStep?.line_number && (
                    <span style={{ fontSize: "0.78rem", color: "var(--accent-green)" }}>
                      Line {activeStep.line_number}
                      {activeStep.end_line && activeStep.end_line > activeStep.line_number
                        ? `–${activeStep.end_line}`
                        : ""}
                    </span>
                  )}
                </div>
                <div ref={codeBodyRef} className="sim-code-body">
                  {codeLines.map((line, idx) => {
                    const lineNo = idx + 1;
                    const lineTokens = tokenLines[idx] || [];
                    const startLn = activeStep?.line_number;
                    const endLn = activeStep?.end_line || startLn;
                    const isActive = Boolean(startLn) && lineNo >= startLn && lineNo <= endLn;
                    const isVisited = !isActive && visitedLines.has(lineNo);
                    const rowCls = isActive
                      ? "sim-code-line sim-code-line-active"
                      : isVisited
                        ? "sim-code-line sim-code-line-visited"
                        : "sim-code-line";

                    return (
                      <div key={`sim-ln-${lineNo}`} className={rowCls}>
                        <span className="diff-line-no">{lineNo}</span>
                        <span>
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
              </div>

              {/* Right Column: Output + Function calls */}
              <div className="sim-right-stack">
                <div className="sim-pane" aria-label="Program Output pane">
                  <div className="sim-pane-header">
                    <div style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
                      <span>Output</span>
                      {stdoutUpdated && <span className="updated-pill">Updated</span>}
                    </div>
                    <div style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }}>
                      {hasIssueAhead && firstIssueLine && firstIssueLine < 999999 && (
                        <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                          Issue ahead on Line {firstIssueLine}
                        </span>
                      )}
                      {hasTraceIssue ? (
                        <StatusBadge
                          status="FAIL"
                          labelOverride={simulation?.partial_trace ? "Partial Trace" : "Trace Issue"}
                        />
                      ) : needsInputNotice ? (
                        <StatusBadge status="FOLLOWUP_REQUIRED" labelOverride="Awaiting Input" />
                      ) : !isCompleted ? (
                        <StatusBadge
                          status="COUNTERFACTUAL"
                          labelOverride={`Running · Step ${safeStepIndex + 1}/${totalSteps}`}
                        />
                      ) : simulation?.incomplete_output ? (
                        <StatusBadge status="FOLLOWUP_REQUIRED" labelOverride="Step Limit Reached" />
                      ) : (
                        <StatusBadge status="CONFIRMED" labelOverride="Exit 0 · Static Trace" />
                      )}
                    </div>
                  </div>
                  {needsInputNotice && (
                    <div
                      className="alert-box alert-amber"
                      role="status"
                      style={{ margin: "0.65rem 0.75rem 0", fontSize: "0.84rem" }}
                    >
                      Waiting for input ({promptText}). Enter values below and click{" "}
                      <strong>Run With Input</strong>.
                    </div>
                  )}
                  <pre
                    className={`sim-output-box${!currentStdout ? " sim-output-muted" : ""}`}
                    aria-live="polite"
                  >
                    {currentStdout ||
                      (isCompleted
                        ? "Program finished with no console output."
                        : "No output yet — step forward to execute print statements.")}
                  </pre>
                </div>

                <div className="sim-pane" aria-label="Function calls pane">
                  <div className="sim-pane-header">
                    <span>Function calls</span>
                    <span style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                      {callFrames.length} active frame(s)
                    </span>
                  </div>
                  <div className="sim-calls-body">
                    {callFrames.length === 0 ? (
                      <span style={{ fontSize: "0.86rem", color: "var(--text-muted)" }}>
                        No active function calls.
                      </span>
                    ) : (
                      callFrames.map((frame, idx) => {
                        const badge = frameStateBadge(frame?.state);
                        return (
                          <div
                            key={`${frame?.depth ?? 0}-${formatJsxValue(frame?.label)}-${idx}`}
                            className={frameClassName(frame?.state)}
                            style={{ marginLeft: `${(Number(frame?.depth) || 0) * 18}px` }}
                          >
                            <code>{formatJsxValue(frame?.label)}</code>
                            {badge && <span className="call-frame-tag">{badge}</span>}
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* Action Bar */}
            <div className="sim-action-bar">
              <div style={{ display: "flex", alignItems: "center", gap: "0.55rem", flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-step-emerald"
                  onClick={handlePrimaryNextOrRestart}
                >
                  {isCompleted ? "Start over" : "Next step"}
                </button>

                <button
                  type="button"
                  className="btn"
                  aria-label="Previous step"
                  title="Previous step"
                  disabled={safeStepIndex === 0}
                  onClick={() => {
                    setIsPlaying(false);
                    setStepIndex((i) => Math.max(0, i - 1));
                  }}
                >
                  ↶
                </button>

                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    if (!isPlaying && isCompleted) {
                      setStepIndex(0);
                    }
                    setIsPlaying((p) => !p);
                  }}
                >
                  {isPlaying ? "⏸ Pause" : "▶ Play"}
                </button>

                <div style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                  <label
                    htmlFor="sim-speed-select"
                    style={{ fontSize: "0.82rem", color: "var(--text-secondary)", fontWeight: 600 }}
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

              <div style={{ display: "flex", alignItems: "center", gap: "0.6rem", flexWrap: "wrap" }}>
                {activeStep?.loop_state && (
                  <span className="loop-tracker-pill">
                    Iteration #{activeStep.loop_state.iteration} ·{" "}
                    {activeStep.loop_state.status.replace("_", " ")}
                  </span>
                )}
                <span
                  style={{
                    fontWeight: 700,
                    fontSize: "0.92rem",
                    color: "var(--text-secondary)",
                    fontFamily: "var(--font-mono)",
                  }}
                >
                  Step {safeStepIndex + 1} of {totalSteps}
                </span>
              </div>
            </div>

            {/* Bottom Explanation Card */}
            {activeStep && (
              <div className="explanation-card" aria-live="polite">
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    flexWrap: "wrap",
                    gap: "0.45rem",
                  }}
                >
                  <div className="explanation-title">
                    Line {activeStep.line_number ?? "?"}
                    {activeStep.end_line && activeStep.end_line > activeStep.line_number
                      ? `–${activeStep.end_line}`
                      : ""}{" "}
                    · Explanation
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}>
                    {activeStep.control_flow_role && (
                      <span className="badge badge-neutral">
                        {formatJsxValue(activeStep.control_flow_role)}
                      </span>
                    )}
                    {callFrames.length > 0 && callFrames[callFrames.length - 1]?.label && (
                      <span className="badge badge-green">
                        {activeStep.flow_phase === "TERMINATE" ||
                        activeStep.control_flow_role === "PROGRAM END"
                          ? String(callFrames[callFrames.length - 1].label).includes("<script>")
                            ? "Script completed"
                            : "Finished"
                          : `Running: ${formatJsxValue(callFrames[callFrames.length - 1].label)}`}
                      </span>
                    )}
                  </div>
                </div>
                <p className="explanation-text">
                  {renderFormattedNote(activeStep.beginner_note || activeStep.explanation || "")}
                </p>

                {activeStep.whats_not_happening && (
                  <div style={{ fontSize: "0.88rem", color: "var(--text-secondary)" }}>
                    <strong>Not happening right now:</strong>{" "}
                    {renderFormattedNote(activeStep.whats_not_happening)}
                  </div>
                )}

                {activeStep.step_error && typeof activeStep.step_error === "object" && (
                  <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.25rem" }}>
                    <strong>{formatJsxValue(activeStep.step_error.title || "Error")}:</strong>{" "}
                    {renderFormattedNote(activeStep.step_error.message)}
                    {activeStep.step_error.fix_hint && (
                      <div style={{ marginTop: "0.25rem" }}>
                        <strong>Fix hint:</strong> {renderFormattedNote(activeStep.step_error.fix_hint)}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </section>

      {/* Secondary Input, Variable Watch, Structure Summary & Collapsible Timeline */}
      <div className="stdin-bar">
        <label
          htmlFor="sim-stdin-input"
          style={{ fontSize: "0.86rem", fontWeight: 700, color: "var(--text-secondary)" }}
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

      {totalSteps > 0 && !editMode && (
        <>
          <div className="grid-2">
            <div className="evidence-item">
              <div
                style={{
                  fontSize: "0.88rem",
                  fontWeight: 700,
                  color: "var(--text-secondary)",
                  marginBottom: "0.45rem",
                }}
              >
                Live Variables &amp; Call Stack
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginBottom: "0.55rem" }}>
                {callStackList.map((frame, i) => (
                  <code
                    key={`${formatJsxValue(frame)}-${i}`}
                    style={{
                      padding: "0.22rem 0.45rem",
                      borderRadius: "5px",
                      background: "var(--bg-panel-alt)",
                      border: "1px solid var(--border-subtle)",
                      fontSize: "0.8rem",
                    }}
                  >
                    {formatJsxValue(frame)}
                  </code>
                ))}
              </div>

              {varEntries.length === 0 ? (
                <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                  No local variables declared in this frame yet.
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
                      const safeVal = formatJsxValue(val);
                      const changed =
                        changedSet.has(name) ||
                        (prevStep !== null && formatJsxValue(prevVars[name]) !== safeVal);
                      return (
                        <tr key={name} className={changed ? "var-changed" : undefined}>
                          <td>
                            <code>{name}</code>
                            {changed && <span className="updated-pill">UPDATED</span>}
                          </td>
                          <td>
                            {(() => {
                              const arrItems = parseArrayDisplayItems(safeVal);
                              if (arrItems) {
                                return arrItems.length === 0 ? (
                                  <code>[]</code>
                                ) : (
                                  <div className="array-pill-row" aria-label={`Array ${name} elements`}>
                                    {arrItems.map((el, idx) => (
                                      <span key={`${name}-${idx}`} className="array-pill">
                                        <span className="array-pill-idx">[{idx}]</span>
                                        <span>{el}</span>
                                      </span>
                                    ))}
                                  </div>
                                );
                              }
                              return <code>{safeVal}</code>;
                            })()}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              {linkedListNodes.length > 0 && (
                <AnimatedLinkedListSvg nodes={linkedListNodes} />
              )}
              <CodeStructureSummary report={simulation?.code_structure_report} />
            </div>
          </div>

          <details className="gantt-details">
            <summary>Step Timeline ({totalSteps} steps)</summary>
            <div className="gantt-legend" aria-label="Timeline color key">
              <span className="gantt-legend-item">
                <span className="gantt-legend-dot" style={{ background: "#3b82f6" }} />
                Init / Assign
              </span>
              <span className="gantt-legend-item">
                <span className="gantt-legend-dot" style={{ background: "#a855f7" }} />
                Call / Override
              </span>
              <span className="gantt-legend-item">
                <span className="gantt-legend-dot" style={{ background: "#f59e0b" }} />
                Condition True
              </span>
              <span className="gantt-legend-item">
                <span className="gantt-legend-dot" style={{ background: "#ef4444" }} />
                Cond False / Error
              </span>
              <span className="gantt-legend-item">
                <span className="gantt-legend-dot" style={{ background: "#10b981" }} />
                Output / Return
              </span>
            </div>

            <div className="gantt-scroll" style={{ marginTop: "0.65rem" }}>
              <div className="gantt-track" role="list" aria-label="Step-by-step execution blocks">
                {steps.map((step, idx) => {
                  const tone = formatJsxValue(step?.color_token || "blue");
                  const isActive = idx === safeStepIndex;
                  const isFuture = idx > safeStepIndex;
                  const tagText = shortBlockTag(step);
                  const changedList = Array.isArray(step?.changed_variables) ? step.changed_variables : [];
                  const detailText =
                    formatJsxValue(step?.timeline_detail) ||
                    (changedList.length
                      ? changedList.map((v) => formatJsxValue(v)).join(", ")
                      : formatJsxValue(step?.whats_happening || step?.flow_badge || ""));
                  return (
                    <button
                      key={step?.step_number ?? idx}
                      type="button"
                      role="listitem"
                      className={`gantt-block gantt-tone-${tone} ${
                        isActive ? "gantt-block-active" : ""
                      } ${isFuture ? "gantt-block-future" : ""}`}
                      onClick={() => {
                        setIsPlaying(false);
                        setEditMode(false);
                        setStepIndex(idx);
                      }}
                      title={`Step ${step?.step_number ?? idx + 1} (Line ${step?.line_number ?? "?"}) — ${tagText}: ${formatJsxValue(
                        step?.whats_happening || step?.explanation
                      )}`}
                    >
                      <span className="gantt-tile-meta">
                        S{step?.step_number ?? idx + 1} · L{step?.line_number ?? "?"}
                      </span>
                      <span className="gantt-tile-tag">{tagText}</span>
                      <span className="gantt-tile-detail">{detailText}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {activeStep && (
              <div className="gantt-flow-strip" aria-live="polite">
                <strong>
                  Step {activeStep.step_number ?? safeStepIndex + 1} / {totalSteps}
                </strong>
                <span>·</span>
                <code>
                  Line {activeStep.line_number ?? "?"}
                  {activeStep.next_line_number ? ` → Line ${activeStep.next_line_number}` : " → End"}
                </code>
                <span>·</span>
                <span>{formatJsxValue(activeStep.jump_summary || activeStep.whats_happening)}</span>
              </div>
            )}
          </details>
        </>
      )}
    </div>
  );
}
