import { useState } from "react";
import { tokenizeCodeLines } from "../utils/syntaxHighlighter.js";

const SUPPORTED_LANGUAGES = [
  "Python",
  "C",
  "C++",
  "Java",
  "JavaScript",
  "Rust",
  "Go",
  "TypeScript",
];

const VISUAL_PILLARS = [
  {
    id: "analyze",
    accentCls: "pillar-accent-emerald",
    kicker: "01 · Analyze",
    title: "Static AST Inspection",
    body: "Parse syntax trees across 8 languages, flag pointer or bounds issues, and classify DSA patterns.",
    chipLeft: "Topic: Dynamic Programming",
    chipRight: "0 Issues",
  },
  {
    id: "optimize",
    accentCls: "pillar-accent-blue",
    kicker: "02 · Optimize",
    title: "Big-O Verification",
    body: "Compare current Time and Space estimates against syntax-checked, output-verified improvements.",
    chipLeft: "O(2^n) → O(n)",
    chipRight: "Output Verified",
  },
  {
    id: "simulate",
    accentCls: "pillar-accent-amber",
    kicker: "03 · Simulate",
    title: "Line-by-Line Trace",
    body: "Watch call frames expand, loops iterate, DP tables transition, and stdout update safely.",
    chipLeft: "DP State Transition",
    chipRight: "L6 → L7",
  },
  {
    id: "prove",
    accentCls: "pillar-accent-violet",
    kicker: "04 · Prove",
    title: "Auditable Logic Proof",
    body: "Answer counterfactual code probes tied directly to source spans and plain-English rubric checks.",
    chipLeft: "2 / 2 Checks Passed",
    chipRight: "90% Verified",
  },
];

const PREVIEW_STAGES = [
  {
    id: "analyze",
    label: "1. Analyze",
    heading: "Static AST & Topic Classification",
    badge: "Linked List · 0 Issues",
    bullets: [
      "Valid Python syntax with bounded AST depth and node caps.",
      "Detected class Node.__init__ (L1–L4) and traverse(head) (L6–L10).",
      "Pointer guard `while temp.next is not None:` matched on line 8.",
    ],
    language: "python",
    code: `class Node:\n    def __init__(self, data):\n        self.data = data\n        self.next = None\n\ndef traverse(head):\n    temp = head\n    while temp.next is not None:\n        print(temp.data)\n        temp = temp.next`,
    consoleLine: "$ analyze -> 2 concepts detected (linked_list_traversal, loops, functions)",
  },
  {
    id: "optimize",
    label: "2. Optimize",
    labelTitle: "Big-O Speedup Verification",
    heading: "Original vs. Iterative DP Suggestion",
    badge: "O(2^n) → O(n) · Output Verified",
    bullets: [
      "Original recursion branches twice per call without memoization: Time O(2^n), Space O(n).",
      "Iterative rolling DP computes the same output in one linear pass: Time O(n), Space O(1).",
      "Both versions verified to emit identical stdout (`8`) across bounded execution traces.",
    ],
    language: "python",
    code: `def fib(n):\n    if n <= 1:\n        return n\n    prev_val, curr_val = 0, 1\n    for _ in range(2, n + 1):\n        prev_val, curr_val = curr_val, prev_val + curr_val\n    return curr_val\nprint(fib(6))`,
    consoleLine: "$ stdout verified: 8 === 8 (static parse + bounded trace passed)",
  },
  {
    id: "simulate",
    label: "3. Simulate",
    heading: "Call Frames, Variables & Stdout",
    badge: "OVERRIDE · Dynamic Dispatch",
    bullets: [
      "Active Line 12: `salary = basicSalary + allowance` sets `salary = 40000`.",
      "Call stack: `Main.main()` (waiting) → `PermanentEmployee.calculateSalary()` (active).",
      "Control-flow tag explicitly highlights polymorphic override resolution.",
    ],
    language: "java",
    code: `class PermanentEmployee extends Employee {\n    int basicSalary = 30000;\n    int allowance = 10000;\n    @Override\n    void calculateSalary() {\n        salary = basicSalary + allowance;\n        System.out.println("Permanent Employee Salary: " + salary);\n    }\n}`,
    consoleLine: "stdout> Permanent Employee Salary: 40000",
  },
  {
    id: "probe",
    label: "4. Probe",
    heading: "Counterfactual Reasoning Probe",
    badge: "COUNTERFACTUAL · LL_PREDICT_01",
    bullets: [
      "Mutates `while temp.next is not None:` → `while temp is not None:` to isolate edge behavior.",
      "Checks three causal invariants: tail node printed, `temp == None` exit, and `head = None` safety.",
      "Routes partial or terse responses to a concrete node trace follow-up instead of false negatives.",
    ],
    language: "python",
    code: `def traverse(head):\n    temp = head\n-   while temp.next is not None:\n+   while temp is not None:\n        print(temp.data)\n        temp = temp.next`,
    consoleLine: "probe> Trace [10] -> [20] -> None: what changes at tail node and head = None?",
  },
  {
    id: "report",
    label: "5. Report",
    heading: "5-Step Auditable Evidence Proof",
    badge: "Fully Verified Proof · 90% Verified",
    bullets: [
      "Step 1–2: Exact syntax-highlighted lines paired with the counterfactual question asked.",
      "Step 3–4: Structured reasoning excerpt matched against individual rubric invariants.",
      "Step 5: Educator review controls and clear recommendation for untested concepts.",
    ],
    language: "python",
    code: `# Proof Chain #1 (linked_list_traversal)\n# Lines 6-10 -> Question LL_PREDICT_01\n# Check 1 (INV_1): Final node printed [SATISFIED]\n# Check 2 (INV_2): Exits at temp == None [SATISFIED]\n# Check 3 (INV_3): Empty list head=None safe [SATISFIED]`,
    consoleLine: "proof> traceability_complete = true · 5 proof edges verified",
  },
];

const OUTCOME_HIGHLIGHTS = [
  {
    title: "Deterministic Diagnostics & Optimization",
    body: "Static AST/CST parsing and complexity checks across 8 languages with zero arbitrary code execution.",
  },
  {
    title: "Transparent Execution Stepper",
    body: "Inspect exact line jumps, recursion unwinding, DP table transitions, and optional stdin binding.",
  },
  {
    title: "Line-Backed Proof Reports",
    body: "Every verdict connects back to highlighted source spans, rubric invariants, and clear next steps.",
  },
];

function StaticHighlightedPreview({ code, language }) {
  const lines = String(code || "").split("\n");
  const tokenLines = tokenizeCodeLines(code || "", language);

  return (
    <div className="proof-code-box" aria-hidden="true">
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

export default function EntryAuthPage({ onOpenAuthModal, onGuestEntry }) {
  const [activeStageId, setActiveStageId] = useState("analyze");
  const activeStage =
    PREVIEW_STAGES.find((stage) => stage.id === activeStageId) || PREVIEW_STAGES[0];

  return (
    <div className="landing-page">
      {/* Focused Hero Section */}
      <section id="what" className="landing-hero" aria-labelledby="hero-heading">
        <span className="hero-eyebrow">
          <span className="hero-eyebrow-dot" aria-hidden="true" />
          CODE DIAGNOSTICS &amp; VISUAL EXECUTION
        </span>

        <h2 id="hero-heading" className="landing-hero-title">
          Inspect Code. Trace Logic. Verify Mastery.
        </h2>

        <p className="landing-hero-subtitle">
          Multi-language static diagnostics, complexity optimization, step-by-step execution, and line-backed reasoning verification.
        </p>

        <div className="landing-cta-row">
          <button
            type="button"
            className="btn btn-primary btn-hero"
            onClick={() => onOpenAuthModal("signin")}
          >
            Open Workspace
          </button>
          <a href="#preview" className="btn btn-hero" style={{ textDecoration: "none" }}>
            Explore Workflow ↓
          </a>
        </div>
      </section>

      {/* 4-Card Visual Pillars Band */}
      <section id="workflow" className="landing-section" aria-label="Core workflow pillars">
        <div className="pillars-grid">
          {VISUAL_PILLARS.map((pillar) => (
            <article key={pillar.id} className="pillar-card">
              <div className={`pillar-accent-strip ${pillar.accentCls}`} />
              <div className="pillar-body">
                <span className="pillar-kicker">{pillar.kicker}</span>
                <h3 className="landing-card-title">{pillar.title}</h3>
                <p className="landing-card-body" style={{ fontSize: "0.9rem" }}>
                  {pillar.body}
                </p>
                <div className="pillar-preview-chip">
                  <span>{pillar.chipLeft}</span>
                  <strong style={{ color: "var(--accent-green)" }}>{pillar.chipRight}</strong>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Interactive Platform Preview Band */}
      <section id="preview" className="landing-section" aria-labelledby="preview-heading">
        <h3 id="preview-heading" className="landing-section-heading">
          Platform Preview
        </h3>
        <div className="preview-band">
          <div className="preview-tabs" role="tablist" aria-label="Workflow stage preview">
            {PREVIEW_STAGES.map((stage) => (
              <button
                key={stage.id}
                type="button"
                role="tab"
                className="preview-tab"
                aria-selected={activeStage.id === stage.id}
                onClick={() => setActiveStageId(stage.id)}
              >
                {stage.label}
              </button>
            ))}
          </div>

          <div className="preview-split">
            <div className="preview-pane">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                <strong style={{ fontSize: "1rem", color: "var(--text-heading)" }}>
                  {activeStage.heading}
                </strong>
                <span className="badge badge-green">{activeStage.badge}</span>
              </div>
              <ul style={{ margin: 0, paddingLeft: "1.2rem", color: "var(--text-secondary)", fontSize: "0.92rem", display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                {activeStage.bullets.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="preview-pane">
              <StaticHighlightedPreview
                code={activeStage.code}
                language={activeStage.language}
              />
              <div className="preview-console-strip">{activeStage.consoleLine}</div>
            </div>
          </div>
        </div>
      </section>

      {/* Supported Languages & Compact Outcomes Strip */}
      <section id="capabilities" className="landing-section" aria-labelledby="outcomes-heading">
        <div id="languages" style={{ display: "flex", justifyContent: "center" }}>
          <div className="landing-lang-line" aria-label="Supported languages">
            {SUPPORTED_LANGUAGES.join(" · ")}
          </div>
        </div>

        <h3 id="outcomes-heading" className="landing-section-heading">
          Built for Deep Code Inspection
        </h3>

        <div className="outcomes-strip">
          {OUTCOME_HIGHLIGHTS.map((item) => (
            <article key={item.title} className="landing-card">
              <h4 className="landing-card-title">{item.title}</h4>
              <p className="landing-card-body">{item.body}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Bottom Rounded CTA Banner */}
      <section className="cta-banner" aria-labelledby="cta-heading">
        <h3 id="cta-heading" className="cta-banner-title">
          Ready to inspect your code?
        </h3>
        <p style={{ margin: 0, maxWidth: "560px", color: "var(--text-secondary)" }}>
          Sign in to track your workspace history or open a blank multi-language session right away.
        </p>
        <div className="landing-cta-row">
          <button
            type="button"
            className="btn btn-primary btn-hero"
            onClick={() => onOpenAuthModal("signup")}
          >
            Create Account
          </button>
          <button
            type="button"
            className="btn btn-hero"
            onClick={onGuestEntry}
          >
            Continue as Guest
          </button>
        </div>
      </section>

      {/* 4-Column Footer */}
      <footer className="landing-footer" aria-label="Footer navigation">
        <div className="footer-grid">
          <div>
            <h4 className="footer-heading">Platform</h4>
            <ul className="footer-list">
              <li><a href="#workflow" className="footer-link">Workflow</a></li>
              <li><a href="#preview" className="footer-link">Preview</a></li>
              <li><a href="#capabilities" className="footer-link">Capabilities</a></li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Capabilities</h4>
            <ul className="footer-list">
              <li>Static AST Diagnostics</li>
              <li>Big-O Complexity Optimizer</li>
              <li>Step Execution Simulator</li>
              <li>Evidence Proof Timeline</li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Languages</h4>
            <ul className="footer-list">
              <li>Python</li>
              <li>C / C++</li>
              <li>Java</li>
              <li>JS / TS · Rust · Go</li>
            </ul>
          </div>

          <div>
            <h4 className="footer-heading">Account</h4>
            <ul className="footer-list">
              <li>
                <button type="button" className="footer-link" onClick={() => onOpenAuthModal("signin")}>
                  Sign In
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={() => onOpenAuthModal("signup")}>
                  Create Account
                </button>
              </li>
              <li>
                <button type="button" className="footer-link" onClick={onGuestEntry}>
                  Continue as Guest
                </button>
              </li>
            </ul>
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 ConceptTrace</span>
          <span>Code Diagnostics · Visual Execution · Logic Verification</span>
        </div>
      </footer>
    </div>
  );
}
