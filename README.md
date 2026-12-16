# ConceptTrace

**Hackfinity 2026 Domain:** *AI for Everyone: Intelligence & Education*

ConceptTrace is an AST-grounded adaptive code-comprehension assessment workstation. Instead of grading students solely on whether their code runs or whether they can paraphrase a high-level summary, ConceptTrace parses student Python code statically, generates controlled AST counterfactual mutations, and adapts follow-up concrete execution traces to produce an auditable Evidence Graph.

## Core Research Hypothesis

> *Does adaptive, code-grounded counterfactual questioning reveal programming-concept gaps that fixed explanation questions miss?*

Surface memorizers can describe what a function appears to do in general terms (*"traverses the linked list and prints data"*) while still holding fragile mental models about pointer termination, tail-node handling, or `None` edge cases. By mutating exact AST constructs (`while temp.next is not None:` → `while temp is not None:`) and checking response invariants, ConceptTrace separates fluent paraphrasing from causal code comprehension.

## System Architecture

ConceptTrace enforces a strict **deterministic core boundary**: all code parsing, AST mutation, adaptive priority selection, uncertainty tracking, and Evidence Graph construction run deterministically in Python without arbitrary code execution or free-form LLM code rewrites. Optional LLM assistance (`LLM_API_KEY`) is isolated behind strict Pydantic v2 schema validation (`RubricEvaluationOutput`) with a deterministic rule-based invariant matcher fallback.

```mermaid
flowchart LR
    Sub["Student Python Code"] --> Sec["Static Security Guards\n(16KB, 300 lines, 1500 AST nodes, depth 40)"]
    Sec --> AST["Python AST Parser & Concept Detector\n(ast.parse only — zero exec/eval)"]
    AST --> Mut["Controlled Counterfactual Mutator\n(ast.NodeTransformer + ast.unparse)"]
    AST --> Ctrl["Adaptive Priority Controller\nP(c) = U(c) × I(c) × R(c)"]
    Mut --> Ctrl
    Ctrl --> Probe["Probe Delivery & Visual State Trace"]
    Probe --> Eval["Response Evaluator\n(Separated Learner / Question / Evaluator Uncertainty)"]
    LLM["Optional OpenAI-Compatible Scorer\n(Strict Pydantic RubricEvaluationOutput\n+ Deterministic Fallback)"] -.-> Eval
    Eval --> Ctrl
    Eval --> Graph["Auditable Evidence Graph DAG\nCODE_SPAN → CONCEPT → PROBE → RESPONSE → RUBRIC → FINDING"]
```

## REST API Reference

All API endpoints are mounted under `/api`:

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check (`{"status": "ok"}`) |
| `POST` | `/api/submissions` | Validate & store Python submission (`400` on syntax/guard errors) |
| `GET` | `/api/submissions/{submission_id}` | Retrieve stored submission |
| `POST` | `/api/submissions/{submission_id}/analyze` | Run AST concept detector, store evidence spans, initialize assessment |
| `POST` | `/api/assessments/{assessment_id}/start` | Select Question 1 via `P(c) = U(c) × I(c) × R(c)` and persist event |
| `POST` | `/api/assessments/{assessment_id}/answer` | Evaluate response, update uncertainty/status, return next probe or completion |
| `GET` | `/api/reports/{assessment_id}` | Generate/retrieve concept outcomes and traceable Evidence Graph |
| `PATCH` | `/api/events/{event_id}/review` | Record educator review decision (`CONFIRMED` or `OVERRIDDEN`) |
| `GET` | `/api/benchmark` | Run paired Method A vs. Method B prototype benchmark |

## Security, Privacy & Reliability Safeguards

- **Zero Arbitrary Code Execution:** Submitted code is never executed via `exec`, `eval`, or subprocesses—all inspection and counterfactual generation operate strictly on static `ast.parse` trees.
- **Parser DoS & Resource Caps (`backend/app/core/security.py`):** Rejects empty/whitespace submissions, enforces `16,384` byte and `300` line caps, and iteratively caps AST size at `1,500` nodes and `40` nesting levels to prevent recursion crashes.
- **Controlled Mutation Integrity (`backend/app/engine/counterfactual.py`):** Counterfactual variants are built strictly via `ast.NodeTransformer` subclasses, `ast.fix_missing_locations`, `ast.unparse()`, and post-mutation `ast.parse()` verification.
- **Uncertainty Separation & Human-in-the-Loop (`backend/app/engine/evaluator.py`):** Terse/ambiguous responses (`< 6` words or low confidence) route to `insufficient_evidence` (`U=0.80`) and `FOLLOWUP_TRACE` rather than a false negative; right-answer-wrong-reason responses flag `human_review_required=True` for educator confirmation or override.
- **SQLite Concurrency:** Configured with `PRAGMA journal_mode=WAL;`, `PRAGMA busy_timeout=5000;`, and `PRAGMA foreign_keys=ON;`.

## Method A vs. Method B Prototype Benchmark

The `/api/benchmark` endpoint runs a deterministic paired comparison on `sample_data/linked_list_example.py` across two simulated student profiles:

- **Method A (Fixed Explanation Questions):** Scores high-level summary keywords. Passes both **Student A (Deep Reasoner)** and **Student B (Surface Memorizer)** (`hidden_gap_detection = 0%`, `evidence_traceability = 0%`).
- **Method B (ConceptTrace Adaptive Counterfactuals):** Probes `LL_PREDICT_01` (`while temp is not None:`) against 3 ground-truth invariants (`INV_1` tail node printing, `INV_2` `temp == None` exit, `INV_3` empty-list safety). Correctly confirms Student A (`demonstrated`, `U = 0.10`) while exposing Student B's missing invariants (`not_yet_demonstrated`, `U = 0.25`, `hidden_gap_detection = 100%`, `traceability_complete = True`).

> **Scope Limitation:** These benchmark metrics come from a controlled prototype evaluation on `sample_data/linked_list_example.py` using simulated Student A and Student B profiles, not a human classroom pilot.

## Local Development & Verification

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Run the backend test suite:

```bash
cd backend
pytest -v
```

### Frontend

```bash
cd frontend
npm install
npm run dev       # Local dev server at http://localhost:5173 (connects to http://localhost:8000/api)
npm run build     # Production bundle output to frontend/dist/
```

### Single-Service Deployment (Render)

Configured via [`render.yaml`](render.yaml): builds `frontend/dist` with Vite, installs backend Python dependencies, and launches `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, serving both `/api/*` endpoints and the React SPA from one service.
