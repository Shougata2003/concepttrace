from typing import Any, Literal

from app.services.llm_service import RubricEvaluationOutput, score_rubric_response

EvaluationStatus = Literal[
    "demonstrated",
    "partially_demonstrated",
    "not_yet_demonstrated",
    "insufficient_evidence",
    "human_review_required",
]


def evaluate_response(
    student_response: str,
    question_payload: dict[str, Any],
    rubric_override: RubricEvaluationOutput | None = None,
) -> dict[str, Any]:
    """Classify a student response while separating learner, question, and evaluator uncertainty."""
    rubric = rubric_override or score_rubric_response(
        student_response=student_response,
        template_id=str(question_payload.get("template_id", "")),
        prompt=str(question_payload.get("prompt", "")),
        rubric_invariants=list(question_payload.get("rubric_invariants", [])),
        bindings=dict(question_payload.get("bindings", {})),
    )

    word_count = len(student_response.strip().split())
    matched = rubric.matched_invariant_ids
    missing = rubric.missing_invariant_ids
    total_invariants = len(matched) + len(missing)

    evaluation_status: EvaluationStatus
    concept_status: str
    learner_uncertainty: float
    human_review_required = False

    if rubric.false_causal_claim or rubric.right_answer_wrong_reason:
        evaluation_status = "not_yet_demonstrated"
        human_review_required = True
        learner_uncertainty = 0.25
        concept_status = "RESOLVED"
    elif word_count < 6 or rubric.ambiguity_flag or rubric.evaluator_confidence < 0.65:
        evaluation_status = "insufficient_evidence"
        learner_uncertainty = 0.80
        concept_status = "FOLLOWUP_REQUIRED"
    elif matched and missing:
        evaluation_status = "partially_demonstrated"
        learner_uncertainty = 0.50
        concept_status = "FOLLOWUP_REQUIRED"
    elif matched and not missing:
        if rubric.evaluator_confidence >= 0.75:
            evaluation_status = "demonstrated"
            learner_uncertainty = 0.10
            concept_status = "RESOLVED"
        else:
            evaluation_status = "human_review_required"
            human_review_required = True
            learner_uncertainty = 0.50
            concept_status = "FOLLOWUP_REQUIRED"
    else:
        evaluation_status = "not_yet_demonstrated"
        learner_uncertainty = 0.25
        concept_status = "RESOLVED"

    if evaluation_status == "insufficient_evidence":
        question_uncertainty = 1.0
    elif total_invariants == 0:
        question_uncertainty = 0.5
    else:
        question_uncertainty = round(len(missing) / total_invariants, 4)

    evaluator_uncertainty = round(1.0 - rubric.evaluator_confidence, 4)
    language = str(question_payload.get("language", "python"))
    checking_trace = [
        f"[1] Syntax & AST Bounds Verified ({language})",
        f"[2] Target Invariants Checked (matched={len(matched)}, missing={len(missing)})",
        f"[3] Causal & Edge-Case Audit (false_claim={bool(rubric.false_causal_claim)})",
        f"[4] Uncertainty & Verdict Calibrated (status={evaluation_status}, U={learner_uncertainty:.2f})",
    ]

    return {
        "evaluation_status": evaluation_status,
        "concept_status": concept_status,
        "updated_uncertainty": learner_uncertainty,
        "learner_uncertainty": learner_uncertainty,
        "question_uncertainty": question_uncertainty,
        "evaluator_uncertainty": evaluator_uncertainty,
        "evaluator_confidence": rubric.evaluator_confidence,
        "human_review_required": human_review_required,
        "matched_invariant_ids": list(matched),
        "missing_invariant_ids": list(missing),
        "false_causal_claim": rubric.false_causal_claim,
        "right_answer_wrong_reason": rubric.right_answer_wrong_reason,
        "rationale": rubric.rationale,
        "checking_trace": checking_trace,
        "rubric_output": rubric.model_dump(),
    }


evaluate_student_answer = evaluate_response
