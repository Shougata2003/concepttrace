import json
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.analyzers.code_optimizer import analyze_topic_complexity_and_optimization
from app.analyzers.comprehensive_diagnostics import run_comprehensive_diagnostics
from app.analyzers.concept_detector import extract_code_evidence
from app.analyzers.multilang_analyzer import SUPPORTED_LANGUAGES, analyze_source_code
from app.engine.adaptive_engine import AdaptiveEngine
from app.engine.execution_simulator import simulate_code_execution
from app.models.database import get_connection, utc_now_iso
from app.models.schemas import (
    AnalyzeSubmissionResponse,
    DiagnosticsRequest,
    EvidenceItemResponse,
    OptimizeRequest,
    SubmissionCreateRequest,
    SubmissionResponse,
)

router = APIRouter(tags=["submissions"])


def _evidence_type_for_concept(concept: str) -> str:
    return {
        "linked_list_traversal": "ast_traversal",
        "loops": "ast_loop",
        "functions": "ast_function",
    }.get(concept, "ast_node")


@router.post("/diagnostics")
def diagnose_code(payload: DiagnosticsRequest) -> dict[str, Any]:
    return run_comprehensive_diagnostics(
        source_code=payload.source_code,
        language=payload.language,
    )


@router.post("/optimize")
def optimize_code(payload: OptimizeRequest) -> dict[str, Any]:
    return analyze_topic_complexity_and_optimization(
        source_code=payload.source_code,
        language=payload.language,
        stdin_input=payload.stdin_input,
    )


@router.post(
    "/submissions",
    response_model=SubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_submission(payload: SubmissionCreateRequest) -> SubmissionResponse:
    lang = payload.language.strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported language '{payload.language}'. "
                f"Supported languages: {', '.join(SUPPORTED_LANGUAGES)}."
            ),
        )

    diagnostics = run_comprehensive_diagnostics(payload.source_code, language=lang)
    analysis = analyze_source_code(payload.source_code, language=lang)
    if analysis["status"] != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "status": analysis["status"],
                "message": analysis["message"],
                "line": analysis["line"],
                "diagnostics": diagnostics,
            },
        )

    sim_result = simulate_code_execution(
        payload.source_code,
        language=lang,
        stdin_input=payload.stdin_input,
    )
    simulation_summary = {
        "status": sim_result.get("status", "ok"),
        "execution_supported": bool(sim_result.get("execution_supported", True)),
        "supported_execution_languages": sim_result.get("supported_execution_languages", ["python"]),
        "status_message": sim_result.get("status_message", ""),
        "detected_topic": sim_result.get("detected_topic"),
        "final_output": sim_result.get("final_output", ""),
        "stdout_snapshot": sim_result.get("stdout_snapshot", sim_result.get("final_output", "")),
        "total_steps": sim_result.get("total_steps", 0),
        "truncated": bool(sim_result.get("truncated", False)),
        "incomplete_output": bool(sim_result.get("incomplete_output", False)),
        "partial_trace": bool(sim_result.get("partial_trace", False)),
        "needs_input": bool(sim_result.get("needs_input", False)),
        "input_prompts": sim_result.get("input_prompts", []),
        "errors_and_hints": sim_result.get("errors_and_hints", []),
    }

    complexity_opt = analyze_topic_complexity_and_optimization(
        payload.source_code,
        language=lang,
        stdin_input=payload.stdin_input,
    )

    created_at = utc_now_iso()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO submissions (student_ref, language, source_code, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (payload.student_ref, lang, payload.source_code, created_at),
        )
        submission_id = int(cursor.lastrowid)

    return SubmissionResponse(
        id=submission_id,
        student_ref=payload.student_ref,
        language=lang,
        source_code=payload.source_code,
        created_at=created_at,
        diagnostics=diagnostics,
        simulation_summary=simulation_summary,
        complexity_and_optimization=complexity_opt,
    )


@router.get("/submissions/{submission_id}", response_model=SubmissionResponse)
def get_submission(submission_id: int) -> SubmissionResponse:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Submission {submission_id} not found.",
        )

    return SubmissionResponse(
        id=int(row["id"]),
        student_ref=row["student_ref"],
        language=row["language"],
        source_code=row["source_code"],
        created_at=row["created_at"],
    )


@router.post(
    "/submissions/{submission_id}/analyze",
    response_model=AnalyzeSubmissionResponse,
)
def analyze_submission(submission_id: int) -> AnalyzeSubmissionResponse:
    with get_connection() as conn:
        sub_row = conn.execute(
            "SELECT * FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        if sub_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Submission {submission_id} not found.",
            )

        source_code = sub_row["source_code"]
        lang = str(sub_row["language"]).strip().lower()
        report = extract_code_evidence(source_code, language=lang)
        if report["status"] != "ok":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=report["message"],
            )

        conn.execute("DELETE FROM evidence WHERE submission_id = ?", (submission_id,))

        persisted_evidence: list[EvidenceItemResponse] = []
        for concept, items in report["evidence"].items():
            for item in items:
                metadata = {
                    k: v
                    for k, v in item.items()
                    if k not in {"start_line", "end_line", "snippet", "confidence"}
                }
                evidence_type = _evidence_type_for_concept(concept)
                confidence = float(item.get("confidence", 1.0))
                cursor = conn.execute(
                    """
                    INSERT INTO evidence (
                        submission_id, concept, evidence_type, start_line, end_line,
                        snippet, detector_confidence, metadata_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        submission_id,
                        concept,
                        evidence_type,
                        int(item["start_line"]),
                        int(item["end_line"]),
                        str(item["snippet"]),
                        confidence,
                        json.dumps(metadata),
                    ),
                )
                persisted_evidence.append(
                    EvidenceItemResponse(
                        id=int(cursor.lastrowid),
                        submission_id=submission_id,
                        concept=concept,
                        evidence_type=evidence_type,
                        start_line=int(item["start_line"]),
                        end_line=int(item["end_line"]),
                        snippet=str(item["snippet"]),
                        detector_confidence=confidence,
                        metadata=metadata,
                    )
                )

        engine = AdaptiveEngine(source_code, language=lang)
        concept_states_payload: dict[str, Any] = {
            cid: {
                "concept_id": state.concept_id,
                "importance": state.importance,
                "relevance": state.relevance,
                "uncertainty": state.uncertainty,
                "question_count": state.question_count,
                "status": state.status,
            }
            for cid, state in engine.concept_states.items()
        }

        assess_cursor = conn.execute(
            """
            INSERT INTO assessments (
                submission_id, status, concept_states_json,
                used_template_ids_json, last_probe_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                "INITIALIZED",
                json.dumps(concept_states_payload),
                json.dumps([]),
                None,
                utc_now_iso(),
            ),
        )
        assessment_id = int(assess_cursor.lastrowid)

    return AnalyzeSubmissionResponse(
        submission_id=submission_id,
        assessment_id=assessment_id,
        detected_concepts=report["concepts"],
        evidence=persisted_evidence,
    )
