# ConceptTrace

**Live Deployment:** https://concepttrace.onrender.com  
**Category:** *Developer Education, Code Diagnostics & Logic Verification*  
**Verification:** **126 passing pytest tests** · Zero arbitrary code execution (`eval` / `exec` / subprocesses)

ConceptTrace is a multi-language, AST-grounded adaptive code-comprehension assessment and visual execution workstation. Instead of grading learners solely on whether their code runs or whether they can paraphrase a high-level summary, ConceptTrace parses student submissions statically across **8 programming languages** (**Python**, **C**, **C++**, **Java**, **JavaScript**, **Rust**, **Go**, and **TypeScript**), runs Big-O complexity optimization and controlled AST/CST counterfactual probes across all 8 languages, provides bounded step-by-step Python execution tracing up to 250 steps, and produces an auditable Evidence Graph.

## Core Research Hypothesis

> *Does adaptive, code-grounded counterfactual questioning reveal programming-concept gaps that fixed explanation questions miss?*

Surface memorizers can describe what a function appears to do in general terms (*"traverses the linked list and prints data"*) while still holding fragile mental models about pointer termination, tail-node handling, or `None` / `NULL` / `nullptr` / `null` / `nil` edge cases. By mutating exact syntax-tree constructs (`while temp.next is not None:` → `while temp is not None:`, `while (temp->next != NULL)` → `while (temp != NULL)`, `for temp.Next != nil` → `for temp != nil`, etc.) and checking response invariants, ConceptTrace separates fluent paraphrasing from causal code comprehension.

## System Architecture

ConceptTrace enforces a strict **deterministic core boundary**: all code parsing, AST/CST mutation, step-by-step execution simulation, adaptive priority selection, uncertainty tracking, and Evidence Graph construction run deterministically in Python without arbitrary code execution or free-form LLM code rewrites. Optional LLM assistance (`LLM_API_KEY`) is isolated behind strict Pydantic v2 schema validation (`RubricEvaluationOutput`, `extra="forbid"`) with a deterministic rule-based invariant matcher fallback.

```mermaid
flowchart LR
    Auth["Entry Auth Gate\n(Email/Password PBKDF2 + Google OAuth + Guest Demo)"] --> Sub["8-Language Code Submission\n(Python, C, C++, Java, JS, Rust, Go, TS)"]
    Sub --> Sec["Static Security Guards\n(16KB, 300 lines, 1500 AST nodes, depth 40)"]
    Sec --> AST["Deterministic Parser & Concept Detector\n(Python ast.parse + Tree-sitter CST — zero exec/eval)"]
    AST --> Sim["Bounded Python Step Simulator\n(POST /api/simulate — Python AST trace max 250 steps; static structure for 7 langs)"]
    AST --> Mut["Controlled Counterfactual Mutator\n(AST NodeTransformer / CST Span + Re-parse Check)"]
    AST --> Ctrl["Adaptive Priority Controller\nP(c) = U(c) × I(c) × R(c)"]
    Mut --> Ctrl
    Ctrl --> Probe["Probe Delivery & Visual State Trace"]
    Probe --> Eval["Response Evaluator\n(Separated Learner / Question / Evaluator Uncertainty + Checking Trace)"]
    LLM["Optional OpenAI-Compatible Scorer\n(Strict Pydantic RubricEvaluationOutput\n+ <student_response> Delimiters)"] -.-> Eval
    Eval --> Ctrl
    Eval --> Graph["Auditable Evidence Graph DAG\nCODE_SPAN → CONCEPT → PROBE → RESPONSE → RUBRIC → FINDING"]
```

## Key Capabilities

### 1. Multi-Language Static Analysis & Counterfactual Engine
- **Supported Languages:** `python`, `c`, `cpp`, `java`, `javascript`, `rust`, `go`, and `typescript`.
- **Python Core (`python_parser.py` & `concept_detector.py`):** Uses Python's stdlib `ast.parse` with iterative depth/node-count guards and deterministic `ast.NodeTransformer` mutations (`WhilePointerConditionTransformer`, `RemovePointerAdvanceTransformer`, `RangeLenMinusOneTransformer`).
- **Tree-sitter CST Engine (`multilang_analyzer.py`):** Uses `tree-sitter` and `tree-sitter-language-pack` to detect syntax errors with exact line numbers, enforce the same `1,500`-node and `40`-depth caps, extract `linked_list_traversal`, `loops`, and `functions` spans, and verify every counterfactual CST mutation re-parses with `has_error == False`.

### 2. Bounded Python Execution Simulator (`POST /api/simulate`)
- **Python Live Trace (`SIMULATION_SUPPORTED_LANGUAGES = {"python"}`):** Safely walks Python `ast.Module` trees with **zero `eval()`, `exec()`, `compile()`, or subprocess execution**, capped at `MAX_SIMULATION_STEPS = 250` (`status: "partial"` on unsupported constructs or infinite loops, `"needs_input"` when awaiting `input()`, `"error"` on runtime bounds/division errors, `"ok"` on clean completion).
- Emits step-by-step frames (`FUNCTION_DEF`, `FUNCTION_CALL`, `CONDITION_TRUE`, `CONDITION_FALSE`, `LOOP_ITERATION`, `VARIABLE_ASSIGN`, `POINTER_ADVANCE`, `DP_TRANSITION`, `DS_UPDATE`, `CONSOLE_OUTPUT`, `RETURN`) paired with `stdout_snapshot`, `call_frames`, live `variables`, and `linked_list_nodes`.
- **Static-Only Mode for C, C++, Java, JavaScript, Rust, Go & TypeScript:** Returns `status: "static_only"` (`execution_supported: false`, `steps: []`, `final_output: ""`) with populated `code_structure_report` and `detected_topic` from Tree-sitter static analysis—keeping diagnostics, Big-O complexity, optimization, counterfactual probes, and Evidence Reports active across all 8 languages without running inaccurate multi-language output approximations.

### 3. Topic/DSA Detection, Big-O Complexity & Verified Optimization (`POST /api/optimize`)
- Detects DSA & programming patterns (`Linked List`, `Dynamic Programming`, `Tree`, `Graph`, `Queue`, `Stack`, `Binary Search`, `Sorting`, `Recursion`, `OOP / Polymorphism`, `Arrays & Hashing`, `Two Pointers`, `Strings`, `Math / Number Theory`, `Control Flow`, `Functions & Expressions`) across all 8 languages.
- Computes static AST/CST Time & Space estimates (`O(1)`, `O(log n)`, `O(n)`, `O(n log n)`, `O(n^2)`, `O(2^n)`) and produces syntax-verified, output-checked optimized suggestions.

### 4. Entry Authentication & Session Security
- **Email/Password Sign Up & Sign In:** Uses stdlib `hashlib.pbkdf2_hmac("sha256", ...)` with 16-byte random salts, constant-time `hmac.compare_digest` verification, and stateless HMAC-SHA256 signed session tokens (`APP_SECRET_KEY`).
- **Google Sign-In:** Verifies Google Identity ID tokens via `google.oauth2.id_token.verify_oauth2_token` against `GOOGLE_CLIENT_ID` (`VITE_GOOGLE_CLIENT_ID` on frontend).
- **Guest Demo Entry:** One-click workspace entry on the landing page without requiring account registration.

## REST API Reference

All API endpoints are mounted under `/api`:

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check (`{"status": "ok"}`) |
| `POST` | `/api/auth/signup` | Register student or educator account (`409` on duplicate email) |
| `POST` | `/api/auth/login` | Authenticate with email & password (`401` on invalid credentials) |
| `POST` | `/api/auth/google` | Verify Google ID token (`400` if `GOOGLE_CLIENT_ID` unset) |
| `GET` | `/api/auth/me` | Validate Bearer token and return current user profile |
| `POST` | `/api/submissions` | Validate & store code submission in any of the 8 supported languages |
| `GET` | `/api/submissions/{submission_id}` | Retrieve stored submission |
| `POST` | `/api/submissions/{submission_id}/analyze` | Run AST/CST concept detector, store evidence spans, initialize assessment |
| `POST` | `/api/simulate` | Run Python AST step-by-step trace (`max 250 steps`) or `static_only` Tree-sitter structure summary for non-Python |
| `POST` | `/api/optimize` | Detect DSA topic, estimate Big-O complexity, and suggest verified optimization |
| `POST` | `/api/assessments/{assessment_id}/start` | Select Question 1 via `P(c) = U(c) × I(c) × R(c)` and persist event |
| `POST` | `/api/assessments/{assessment_id}/answer` | Evaluate response, emit 4-step `checking_trace`, return next probe or completion |
| `GET` | `/api/reports/{assessment_id}` | Generate/retrieve concept outcomes and traceable Evidence Graph |
| `PATCH` | `/api/events/{event_id}/review` | Record educator review (`CONFIRMED` / `OVERRIDDEN`; optional `X-Educator-Key`) |
| `GET` | `/api/benchmark` | Run paired Method A vs. Method B reference comparison |

## Security, Privacy & Reliability Safeguards

- **Zero Arbitrary Code Execution:** Submitted code is never executed via `exec`, `eval`, `compile`, or subprocesses—all inspection, simulation, and counterfactual generation operate strictly on static `ast.parse` / Tree-sitter CSTs.
- **Parser DoS & Resource Caps (`backend/app/core/security.py`):** Rejects empty/whitespace and null-byte submissions, enforces `16,384` byte and `300` line caps, wraps `ast.parse`/`ast.unparse` against `RecursionError`/`MemoryError`/`ValueError`, and iteratively caps AST/CST size at `1,500` nodes and `40` nesting levels.
- **HTTP Hardening (`backend/app/main.py`):** Enforces explicit `ALLOWED_ORIGINS` CORS allowlist, security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`), sliding-window rate limiting (`30 req/min` on write endpoints), sanitized `500` error handling, and `is_relative_to` path traversal checks on SPA static serving.
- **Prompt-Injection & Schema Isolation (`backend/app/services/llm_service.py`):** Delimits untrusted student answers inside `<student_response>...</student_response>` tags, enforces `ConfigDict(extra="forbid")` on `RubricEvaluationOutput`, and guards the offline matcher against embedded instruction overrides.
- **Educator Review Authorization (`backend/app/api/reports.py`):** Protects `PATCH /api/events/{event_id}/review` with `X-Educator-Key` (`hmac.compare_digest`) whenever `EDUCATOR_API_KEY` is configured.
- **SQLite Concurrency:** Configured with `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`, and `PRAGMA foreign_keys=ON;`.

## Method A vs. Method B Reference Comparison

The `/api/benchmark` endpoint runs a deterministic paired comparison on `sample_data/linked_list_example.py` across two reference reasoning profiles:

- **Method A (Fixed Explanation Questions):** Scores high-level summary keywords. Passes both **Student A (Deep Reasoner)** and **Student B (Surface Memorizer)** (`hidden_gap_detection = 0%`, `evidence_traceability = 0%`).
- **Method B (ConceptTrace Adaptive Counterfactuals):** Probes `LL_PREDICT_01` (`while temp is not None:`) against 3 ground-truth invariants (`INV_1` tail node printing, `INV_2` `temp == None` exit, `INV_3` empty-list safety). Correctly confirms Student A (`demonstrated`, `U = 0.10`) while exposing Student B's missing invariants (`not_yet_demonstrated`, `U = 0.25`, `hidden_gap_detection = 100%`, `traceability_complete = True`).

> **Scope Note:** These comparison metrics come from a controlled deterministic evaluation on `sample_data/linked_list_example.py` using two reference reasoning profiles across 3 concepts and 3 rubric invariants.

## Verification & Local Development

### Test Verification (`pytest`)

Run the full backend test suite across parser security (`test_parser.py`), concept detection (`test_concepts.py`), counterfactuals & Evidence Graph (`test_counterfactual.py`), adaptive engine & uncertainty (`test_adaptive_engine.py`), API workflows (`test_api.py`), security hardening (`test_security_hardening.py`), authentication (`test_auth.py`), multi-language Tree-sitter CSTs (`test_multilang.py`), and bounded execution simulation (`test_simulator.py`):

```bash
cd backend
pytest -v
```

### Backend Local Run

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend Local Run & Build

```bash
cd frontend
npm install
npm run dev       # Local dev server at http://localhost:5173 (connects to http://localhost:8000/api)
npm run build     # Production bundle output to frontend/dist/
```

### Single-Service Deployment (Render)

Configured via [`render.yaml`](render.yaml): builds `frontend/dist` with Vite, installs backend Python dependencies, and launches `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, serving both `/api/*` endpoints and the React SPA at `https://concepttrace.onrender.com`.
