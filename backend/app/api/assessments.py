import json
import sqlite3
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.engine.adaptive_engine import (
    ConceptState,
    apply_evaluation_to_state,
    select_next_probe,
)
from app.engine.evaluator import evaluate_student_answer
from app.models.database import get_connection, utc_now_iso
from app.models.schemas import AnswerRequest, AnswerResponse, QuestionPayloadResponse

router = APIRouter(tags=["assessments"])


def _deserialize_states(raw_json: str) -> dict[str, ConceptState]:
    raw = json.loads(raw_json)
    return {
        cid: ConceptState(
            concept_id=state["concept_id"],
            importance=float(state["importance"]),
            relevance=float(state["relevance"]),
            uncertainty=float(state["uncertainty"]),
            question_count=int(state["question_count"]),
            status=str(state["status"]),
        )
        for cid, state in raw.items()
    }


def _serialize_states(states: dict[str, ConceptState]) -> str:
    return json.dumps(
        {
            cid: {
                "concept_id": s.concept_id,
                "importance": s.importance,
                "relevance": s.relevance,
                "uncertainty": s.uncertainty,
                "question_count": s.question_count,
                "status": s.status,
            }
            for cid, s in states.items()
        }
    )


def _load_evidence_by_concept(
    conn: sqlite3.Connection,
    submission_id: int,
) -> dict[str, list[dict[str, Any]]]:
    rows = conn.execute(
        "SELECT * FROM evidence WHERE submission_id = ? ORDER BY start_line ASC, id ASC",
        (submission_id,),
    ).fetchall()
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["concept"]].append(
            {
                "concept": row["concept"],
                "start_line": int(row["start_line"]),
                "end_line": int(row["end_line"]),
                "snippet": row["snippet"],
                "confidence": float(row["detector_confidence"]),
                "metadata": json.loads(row["metadata_json"]),
            }
        )
    return dict(grouped)


def _insert_event_for_decision(
    conn: sqlite3.Connection,
    assessment_id: int,
    submission_id: int,
    decision: dict[str, Any],
) -> QuestionPayloadResponse:
    q = decision["question"]
    rubric_meta = {
        "rubric_invariants": q.get("rubric_invariants", []),
        "bindings": q.get("bindings", {}),
        "source_span": q.get("source_span", {}),
        "followup_trace_prompt": q.get("followup_trace_prompt"),
    }
    visual_trace = q.get("visual_trace")
    cursor = conn.execute(
        """
        INSERT INTO assessment_events (
            assessment_id, submission_id, question_number, concept, template_id,
            question, question_type, probe_mode, original_code, mutated_code,
            visual_trace_json, rubric_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            assessment_id,
            submission_id,
            int(decision["turn_index"]),
            str(decision["concept"]),
            str(q["template_id"]),
            str(q["prompt"]),
            str(q["question_type"]),
            str(decision["probe_mode"]),
            str(q["original_code"]),
            q.get("mutated_code"),
            json.dumps(visual_trace) if visual_trace is not None else None,
            json.dumps(rubric_meta),
            utc_now_iso(),
        ),
    )
    event_id = int(cursor.lastrowid)
    return QuestionPayloadResponse(
        event_id=event_id,
        question_number=int(decision["turn_index"]),
        concept=str(decision["concept"]),
        template_id=str(q["template_id"]),
        question=str(q["prompt"]),
        question_type=str(q["question_type"]),
        probe_mode=str(decision["probe_mode"]),
        original_code=str(q["original_code"]),
        mutated_code=q.get("mutated_code"),
        source_span=q.get("source_span"),
        visual_trace=visual_trace,
    )


@router.post("/assessments/{assessment_id}/start", response_model=QuestionPayloadResponse)
def start_assessment(assessment_id: int) -> QuestionPayloadResponse:
    with get_connection() as conn:
        assessment_row = conn.execute(
            "SELECT * FROM assessments WHERE id = ?",
            (assessment_id,),
        ).fetchone()
        if assessment_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Assessment {assessment_id} not found.",
            )

        submission_id = int(assessment_row["submission_id"])
        sub_row = conn.execute(
            "SELECT source_code, language FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        if sub_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Submission {submission_id} not found.",
            )

        concept_states = _deserialize_states(assessment_row["concept_states_json"])
        used_template_ids = json.loads(assessment_row["used_template_ids_json"])
        evidence_by_concept = _load_evidence_by_concept(conn, submission_id)

        decision, engine = select_next_probe(
            source_code=sub_row["source_code"],
            concept_states=concept_states,
            evidence_by_concept=evidence_by_concept,
            used_template_ids=used_template_ids,
            language=str(sub_row["language"]),
        )
        if decision["should_stop"] or decision["question"] is None:
            conn.execute(
                "UPDATE assessments SET status = ? WHERE id = ?",
                ("COMPLETED", assessment_id),
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=decision["decision_reason"],
            )

        question_payload = _insert_event_for_decision(
            conn=conn,
            assessment_id=assessment_id,
            submission_id=submission_id,
            decision=decision,
        )
        last_probe_state = {
            "active_concept": engine.active_concept,
            "turn_index": engine.turn_index,
            "probe": engine.last_probe,
        }
        conn.execute(
            """
            UPDATE assessments
            SET status = ?, concept_states_json = ?, used_template_ids_json = ?, last_probe_json = ?
            WHERE id = ?
            """,
            (
                "IN_PROGRESS",
                _serialize_states(engine.concept_states),
                json.dumps(engine.used_template_ids),
                json.dumps(last_probe_state),
                assessment_id,
            ),
        )

    return question_payload


@router.post("/assessments/{assessment_id}/answer", response_model=AnswerResponse)
def answer_assessment(assessment_id: int, payload: AnswerRequest) -> AnswerResponse:
    with get_connection() as conn:
        assessment_row = conn.execute(
            "SELECT * FROM assessments WHERE id = ?",
            (assessment_id,),
        ).fetchone()
        if assessment_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Assessment {assessment_id} not found.",
            )

        event_row = conn.execute(
            "SELECT * FROM assessment_events WHERE id = ? AND assessment_id = ?",
            (payload.event_id, assessment_id),
        ).fetchone()
        if event_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event {payload.event_id} not found for assessment {assessment_id}.",
            )
        if event_row["answer"] is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Event {payload.event_id} has already been answered.",
            )

        submission_id = int(assessment_row["submission_id"])
        sub_row = conn.execute(
            "SELECT source_code, language FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        if sub_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Submission {submission_id} not found.",
            )

        rubric_meta = json.loads(event_row["rubric_json"])
        visual_trace = (
            json.loads(event_row["visual_trace_json"])
            if event_row["visual_trace_json"]
            else None
        )
        question_payload = {
            "template_id": event_row["template_id"],
            "concept": event_row["concept"],
            "language": str(sub_row["language"]),
            "question_type": event_row["question_type"],
            "probe_mode": event_row["probe_mode"],
            "prompt": event_row["question"],
            "original_code": event_row["original_code"],
            "mutated_code": event_row["mutated_code"],
            "visual_trace": visual_trace,
            "rubric_invariants": rubric_meta.get("rubric_invariants", []),
            "bindings": rubric_meta.get("bindings", {}),
            "source_span": rubric_meta.get("source_span", {}),
            "followup_trace_prompt": rubric_meta.get("followup_trace_prompt"),
        }

        eval_result = evaluate_student_answer(
            student_response=payload.answer,
            question_payload=question_payload,
        )

        concept_states = _deserialize_states(assessment_row["concept_states_json"])
        active_concept = str(event_row["concept"])
        if active_concept in concept_states:
            apply_evaluation_to_state(concept_states[active_concept], eval_result)

        updated_rubric = {
            **rubric_meta,
            "matched_invariant_ids": eval_result["matched_invariant_ids"],
            "missing_invariant_ids": eval_result["missing_invariant_ids"],
        }
        conn.execute(
            """
            UPDATE assessment_events
            SET answer = ?, evaluation_status = ?, evaluator_confidence = ?,
                human_review_required = ?, rationale = ?, rubric_json = ?
            WHERE id = ?
            """,
            (
                payload.answer,
                eval_result["evaluation_status"],
                float(eval_result["evaluator_confidence"]),
                int(eval_result["human_review_required"]),
                eval_result["rationale"],
                json.dumps(updated_rubric),
                payload.event_id,
            ),
        )

        used_template_ids = json.loads(assessment_row["used_template_ids_json"])
        last_probe_meta = (
            json.loads(assessment_row["last_probe_json"])
            if assessment_row["last_probe_json"]
            else {}
        )
        turn_index = int(last_probe_meta.get("turn_index", event_row["question_number"]))
        evidence_by_concept = _load_evidence_by_concept(conn, submission_id)

        decision, engine = select_next_probe(
            source_code=sub_row["source_code"],
            concept_states=concept_states,
            evidence_by_concept=evidence_by_concept,
            used_template_ids=used_template_ids,
            last_probe=question_payload,
            active_concept=active_concept,
            turn_index=turn_index,
            language=str(sub_row["language"]),
        )

        next_question: QuestionPayloadResponse | None = None
        assessment_completed = bool(decision["should_stop"] or decision["question"] is None)
        if not assessment_completed:
            next_question = _insert_event_for_decision(
                conn=conn,
                assessment_id=assessment_id,
                submission_id=submission_id,
                decision=decision,
            )
            new_status = "IN_PROGRESS"
            new_last_probe = {
                "active_concept": engine.active_concept,
                "turn_index": engine.turn_index,
                "probe": engine.last_probe,
            }
        else:
            new_status = "COMPLETED"
            new_last_probe = last_probe_meta

        conn.execute(
            """
            UPDATE assessments
            SET status = ?, concept_states_json = ?, used_template_ids_json = ?, last_probe_json = ?
            WHERE id = ?
            """,
            (
                new_status,
                _serialize_states(engine.concept_states),
                json.dumps(engine.used_template_ids),
                json.dumps(new_last_probe),
                assessment_id,
            ),
        )

    return AnswerResponse(
        event_id=payload.event_id,
        assessment_id=assessment_id,
        evaluation_status=eval_result["evaluation_status"],
        evaluator_confidence=float(eval_result["evaluator_confidence"]),
        human_review_required=bool(eval_result["human_review_required"]),
        updated_uncertainty=float(eval_result["updated_uncertainty"]),
        rationale=eval_result["rationale"],
        checking_trace=eval_result.get("checking_trace", []),
        next_question=next_question,
        assessment_completed=assessment_completed,
    )
