# ConceptTrace

**Inspect Code. Trace Logic. Verify Mastery.**

ConceptTrace is a multi-language developer platform for **static code diagnostics, complexity optimization, step-by-step visual execution, and auditable logic verification**. Built with a dark-mode-first Obsidian IDE interface and a strictly static, bounded AST/CST analysis engine, ConceptTrace helps developers, students, and educators move beyond pass/fail execution to verifiable comprehension.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-concepttrace.onrender.com-10B981?style=for-the-badge)](https://concepttrace.onrender.com)
[![Backend Tests](https://img.shields.io/badge/Tests-127%20Passing-059669?style=for-the-badge)](#testing--verification)
[![Security](https://img.shields.io/badge/Execution-Zero%20eval%2Fexec-3B82F6?style=for-the-badge)](#security--safety-model)
[![Languages](https://img.shields.io/badge/Languages-8%20Supported-18181B?style=for-the-badge)](#supported-languages)

---

## Core Workflow

ConceptTrace guides every submission through a unified five-stage workspace:

1. **Analyze & Detect (`1. Code`)** — Paste or write code in a blank-first split-pane IDE with non-ligature syntax highlighting. The backend parses the AST/CST to surface syntax/logic issues, classify the core DSA pattern, estimate Big-O Time & Space complexity, and propose syntax-verified optimizations.
2. **Trace & Simulate (`2. Simulate`)** — Step through execution line by line with explicit control-flow role badges (`FUNCTION CALL`, `RETURN`, `LOOP ITERATION`, `CONDITION CHECK`, `DP STATE TRANSITION`), live call-stack frames, indexed array pill mutations, and a collapsible `stdin`/`stdout` console.
3. **Probe Reasoning (`3. Probe`)** — Answer targeted counterfactual ("what-if") questions tied directly to critical lines in your submission. Responses render safely via Markdown with plain-English rubric breakdowns.
4. **Evidence Proof (`4. Report`)** — Inspect a 5-step vertical **Evidence Proof Timeline** linking every verdict back to exact syntax-highlighted AST code spans, rubric invariants, and recommended next steps.
5. **Reference Benchmark (`Benchmark`)** — Compare a Fixed Explanation Baseline (**Method A**) against ConceptTrace Adaptive Probing (**Method B**) on a controlled deterministic reference suite.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend · React + Vite (Obsidian UI)"]
        UI["Landing Page & Auth Modal<br/>(Dark / Light Mode)"]
        IDE["Split-Pane Code Studio<br/>(Syntax Highlighter + Drawer)"]
        SIM["Step-by-Step Simulator<br/>(Call Stack + Array Pills)"]
        PRB["Logic Probe & SafeMarkdown<br/>(Counterfactual Q&A)"]
        RPT["5-Step Evidence Proof Timeline<br/>(Verdict + Next Steps)"]
    end

    subgraph API["Backend · FastAPI (Python)"]
        SUB["POST /api/submissions<br/>POST /api/optimize"]
        SIMAPI["POST /api/simulate"]
        ASSESS["Assessment & Probe Routes"]
        REP["Report & Benchmark Routes"]
    end

    subgraph Engine["Static Analysis & Bounded Simulation Core"]
        TS["Tree-sitter Multi-Language<br/>AST / CST Parser (8 Languages)"]
        DIAG["Comprehensive Diagnostics<br/>& 16 DSA Topic Classifiers"]
        OPT["Big-O Estimator &<br/>Verified Code Optimizer"]
        STEP["Bounded Static Simulator<br/>(MAX_STEPS=250 · MAX_OPS=2500)"]
        DAG["Evidence DAG Builder<br/>& Rubric Invariant Evaluator"]
    end

    subgraph Data["Persistence & Security"]
        DB[("SQLite App Database")]
        SEC["Zero eval() / exec() / subprocess<br/>Strict CSP: script-src 'self'"]
    end

    UI --> IDE
    IDE --> SUB
    IDE --> SIMAPI
    SIM --> SIMAPI
    PRB --> ASSESS
    RPT --> REP

    SUB --> TS
    TS --> DIAG
    TS --> OPT
    SIMAPI --> STEP
    ASSESS --> DAG
    REP --> DAG

    DIAG --> DB
    DAG --> DB
    STEP -.-> SEC
    UI -.-> SEC
```

---

## Key Capabilities

### 1. Multi-Language Static Diagnostics & Complexity Optimization
- **8 Supported Languages:** Full AST/CST structural parsing across **Python, C, C++, Java, JavaScript, Rust, Go, and TypeScript**.
- **16 Auto-Detected DSA Patterns:** Classifies submissions into *Sorting, Dynamic Programming, Linked List, Tree, Graph, Queue, Stack, Binary Search, Two Pointers, OOP / Polymorphism, Recursion, Arrays & Hashing, Strings, Math / Number Theory, Control Flow,* and *Functions & Expressions*.
- **Big-O Analysis & Verified Optimization:** Computes static Time and Space complexity estimates and suggests cleaner, equivalent code verified through the parser and bounded simulator (`Compare Original vs. Optimized`).

### 2. Bounded Step-by-Step Visual Execution
- **Live Telemetry:** Displays exact active lines (including multi-line statements), `beginner_note` explanations, `control_flow_role` badges, active call frames, and cumulative `stdout_snapshot`.
- **Array & State Visualization:** Renders mutable arrays and vectors as indexed `[i] val` pill chips that update dynamically across swaps and DP state transitions.
- **Multi-Line & Destructuring Support:** Handles multi-line output calls (e.g., Java `System.out.println` with `Arrays.toString`), trailing-operator continuations, C/C++/Java/Go/Rust array initializers, and JS/TS destructuring swaps.
- **Honest Execution Statuses:** Reports clear, accurate badges: `Exit 0 · Static Trace`, `Awaiting Input`, `Partial Trace`, `Step Limit Reached`, or `Trace Issue` (bounds errors / uninitialized variable reads).

### 3. Auditable Logic Probe & Evidence Report
- **Safe Markdown Rendering:** Renders probe questions, answers, and rationales using `react-markdown` and `remark-gfm` with raw HTML disabled and zero `dangerouslySetInnerHTML`.
- **Human-Readable Proof Metrics:** Translates internal rubric tracking into clear labels (`Confidence: XX% Verified`, `Core Impact`, `Tested Directly`, `Key Checks Passed`) while keeping `U(c)`, `I(c)`, and `R(c)` available as secondary tooltips.
- **5-Step Evidence Proof Timeline:** Visually connects *Exact Code Lines Examined → Question Tested → Your Reasoning → Checks Passed vs. Missed → Final Verdict & Next Step*.

### 4. Developer-Grade Obsidian UI
- **Theme-Aware Workspace:** Seamless switching between **Obsidian Dark** (`#09090B` canvas, `#111113` panels, `#27272A` hairline borders, `#10B981` emerald accents) and crisp **Light Mode** across every panel, including the output terminal and code boxes.
- **Precision Editor:** Blank-first workspace with `Tab` / `Shift+Tab` 4-space indentation, non-ligature monospace typography, synchronized selection alignment, diagnostic red underlines, and a collapsible `Input (stdin)` / `Output (stdout)` / `Issues` drawer.

---

## Supported Languages

| Language | Static AST/CST Diagnostics | Topic & Big-O Optimizer | Logic Probe & Evidence Proof | Step Simulator & `stdout` |
| :--- | :---: | :---: | :---: | :---: |
| **Python** | Full | Full | Full | Full (AST-based) |
| **C** | Full | Full | Full | Supported (CST-based) |
| **C++** | Full | Full | Full | Supported (CST-based) |
| **Java** | Full | Full | Full | Supported (CST-based) |
| **JavaScript** | Full | Full | Full | Supported (CST-based) |
| **TypeScript** | Full | Full | Full | Supported (CST-based) |
| **Go** | Full | Full | Full | Supported (CST-based) |
| **Rust** | Full | Full | Full | Supported (CST-based) |

---

## Security & Safety Model

ConceptTrace is engineered to analyze untrusted user code safely on standard cloud hosting without privileged containers:

- **Zero Arbitrary Code Execution:** No `eval()`, `exec()`, `compile()`, or OS subprocess spawning anywhere in the backend.
- **Bounded Static Simulation:** Execution traces are strictly capped (`MAX_SIMULATION_STEPS = 250`, `MAX_INTERNAL_OPS = 2500`) to prevent infinite loops and resource exhaustion.
- **Strict Frontend Hardening:** Enforces `Content-Security-Policy: script-src 'self'`, disables raw HTML injection in Markdown rendering, and forbids `dangerouslySetInnerHTML`.
- **Flexible Access:** Supports guest entry (`Continue as Guest`) as well as authenticated sessions and runtime-configured Google OAuth (`GET /api/auth/config`).

---

## Project Structure

```text
concepttrace/
├── backend/
│   ├── app/
│   │   ├── analyzers/
│   │   │   ├── code_optimizer.py            # Topic/DSA detection, Big-O & optimization
│   │   │   ├── comprehensive_diagnostics.py # Multi-language syntax & logic checks
│   │   │   └── multilang_analyzer.py        # Tree-sitter CST extraction
│   │   ├── api/
│   │   │   ├── assessments.py               # Logic Probe & rubric evaluation routes
│   │   │   ├── reports.py                   # Evidence Report & Benchmark routes
│   │   │   ├── simulator.py                 # Step-by-step simulation endpoint
│   │   │   └── submissions.py               # Code submission & /api/optimize routes
│   │   ├── engine/
│   │   │   ├── adaptive_engine.py           # Counterfactual probe selection
│   │   │   ├── evidence_graph.py            # Auditable proof DAG builder
│   │   │   └── execution_simulator.py       # Bounded AST/CST execution engine
│   │   ├── models/                          # SQLAlchemy DB & Pydantic schemas
│   │   └── services/                        # Report generation & formatting
│   └── tests/                               # 127+ pytest cases
└── frontend/
    └── src/
        ├── components/
        │   ├── AuthModal.jsx                # Sign In / Create Account / Guest modal
        │   ├── BenchmarkModal.jsx           # Method A vs. Method B comparison
        │   ├── CodeEditor.jsx               # Syntax-highlighted editor + underlines
        │   ├── ErrorBoundary.jsx            # Runtime crash isolation
        │   ├── EvidenceReport.jsx           # 5-step vertical proof timeline
        │   ├── ExecutionSimulator.jsx       # Two-column visual stepper + array pills
        │   ├── QuestionCard.jsx             # Logic Probe Q&A card
        │   └── SafeMarkdown.jsx             # CSP-safe Markdown renderer
        ├── pages/
        │   ├── Assessment.jsx               # Logic Probe workspace view
        │   ├── EntryAuthPage.jsx            # Landing page & workflow preview
        │   ├── Home.jsx                     # Split-pane IDE workspace
        │   └── Report.jsx                   # Evidence Report wrapper view
        ├── services/api.js                  # REST API client
        └── index.css                        # Obsidian Dark & Light design tokens
```

---

## API Overview

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health status |
| `GET` | `/api/auth/config` | Runtime Google OAuth availability |
| `POST` | `/api/submissions` | Analyze code (diagnostics, topic, Big-O, optimization & initial trace) |
| `POST` | `/api/optimize` | Run standalone topic detection, Big-O estimation & optimization |
| `POST` | `/api/simulate` | Execute bounded step-by-step simulation with optional `stdin` |
| `POST` | `/api/assessments/{id}/answer` | Submit Logic Probe reasoning & evaluate rubric invariants |
| `GET` | `/api/reports/{assessment_id}` | Fetch structured 5-step Evidence Proof report |
| `GET` | `/api/benchmark` | Fetch controlled Method A vs. Method B comparison metrics |

---

## Local Development

### Prerequisites
- **Python 3.10+**
- **Node.js 18+** & **npm**

### 1. Backend Setup (FastAPI)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and start the server:
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (typically `http://localhost:5173`).

---

## Testing & Verification

Run the automated backend test suite (`127` tests covering API routes, optimizer classification, Big-O estimation, evidence graph consistency, and multi-language simulation):

```bash
cd backend
pytest -v
```

Build the production frontend bundle:

```bash
cd frontend
npm run build
```

---

## Deployment

ConceptTrace is deployed live on **Render** (`https://concepttrace.onrender.com`), serving the compiled Vite static bundle alongside the FastAPI backend.

---

## License & Author

Built and maintained by **Shougata Sikder** ([@Shougata2003](https://github.com/Shougata2003)).
