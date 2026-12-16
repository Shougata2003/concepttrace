from pathlib import Path

from app.engine.adaptive_engine import AdaptiveEngine
from app.engine.evaluator import evaluate_response
from app.services.llm_service import RubricEvaluationOutput

SAMPLE_LINKED_LIST_PATH = (
    Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"
)


def _sample_source() -> str:
    return SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")


def test_multiplication_priority_selects_linked_list_traversal_first() -> None:
    engine = AdaptiveEngine(_sample_source())
    decision = engine.select_next_question()

    assert decision["should_stop"] is False
    assert decision["concept"] == "linked_list_traversal"
    assert decision["probe_mode"] == "COUNTERFACTUAL"
    assert decision["question"] is not None
    assert decision["question"]["template_id"] == "LL_PREDICT_01"
    assert decision["priority_score"] > 0.85
    assert "P=" in decision["decision_reason"]

    ll_priority = engine.concept_states["linked_list_traversal"].priority_score
    loops_priority = engine.concept_states["loops"].priority_score
    funcs_priority = engine.concept_states["functions"].priority_score
    assert ll_priority > loops_priority > funcs_priority


def test_partial_response_keeps_question_2_on_linked_list_with_followup_trace() -> None:
    engine = AdaptiveEngine(_sample_source())
    q1 = engine.select_next_question()
    assert q1["concept"] == "linked_list_traversal"

    eval1 = engine.submit_response("It moves through the list and prints the last node")
    assert eval1["evaluation_status"] == "partially_demonstrated"
    assert eval1["updated_uncertainty"] == 0.50
    assert eval1["human_review_required"] is False
    assert engine.concept_states["linked_list_traversal"].status == "FOLLOWUP_REQUIRED"

    q2 = engine.select_next_question()
    assert q2["should_stop"] is False
    assert q2["concept"] == "linked_list_traversal"
    assert q2["probe_mode"] == "FOLLOWUP_TRACE"
    assert q2["question"] is not None
    assert "[10] -> [20] -> None" in q2["question"]["prompt"]
    assert engine.concept_states["linked_list_traversal"].question_count == 2


def test_terse_response_maps_to_insufficient_evidence_and_followup_trace() -> None:
    engine = AdaptiveEngine(_sample_source())
    engine.select_next_question()

    eval1 = engine.submit_response("prints last node")
    assert eval1["evaluation_status"] == "insufficient_evidence"
    assert eval1["updated_uncertainty"] == 0.80
    assert eval1["human_review_required"] is False
    assert engine.concept_states["linked_list_traversal"].status == "FOLLOWUP_REQUIRED"

    q2 = engine.select_next_question()
    assert q2["concept"] == "linked_list_traversal"
    assert q2["probe_mode"] == "FOLLOWUP_TRACE"


def test_right_answer_wrong_reason_triggers_not_yet_demonstrated_and_human_review() -> None:
    engine = AdaptiveEngine(_sample_source())
    engine.select_next_question()

    eval1 = engine.submit_response(
        "It prints the last node because temp.next skips two nodes"
    )
    assert eval1["evaluation_status"] == "not_yet_demonstrated"
    assert eval1["human_review_required"] is True
    assert eval1["right_answer_wrong_reason"] is True
    assert eval1["false_causal_claim"] is not None
    assert eval1["updated_uncertainty"] == 0.25


def test_demonstrated_response_resolves_concept_and_advances() -> None:
    engine = AdaptiveEngine(_sample_source())
    q1 = engine.select_next_question()
    assert q1["concept"] == "linked_list_traversal"

    eval1 = engine.submit_response(
        "It prints the final node 20 too, exits with temp == None, "
        "and an empty list head = None runs safely without an AttributeError."
    )
    assert eval1["evaluation_status"] == "demonstrated"
    assert eval1["updated_uncertainty"] == 0.10
    assert eval1["human_review_required"] is False
    assert engine.concept_states["linked_list_traversal"].status == "RESOLVED"

    q2 = engine.select_next_question()
    assert q2["should_stop"] is False
    assert q2["concept"] != "linked_list_traversal"
    assert q2["probe_mode"] == "COUNTERFACTUAL"


def test_evaluator_separates_uncertainties_and_handles_borderline_confidence() -> None:
    question_payload = {
        "template_id": "LL_PREDICT_01",
        "prompt": "Predict output",
        "rubric_invariants": [
            {"id": "INV_1", "description": "Prints final node"},
        ],
        "bindings": {"ptr": "temp", "next_attr": "next"},
    }
    override = RubricEvaluationOutput(
        matched_invariant_ids=["INV_1"],
        missing_invariant_ids=[],
        false_causal_claim=None,
        right_answer_wrong_reason=False,
        ambiguity_flag=False,
        evaluator_confidence=0.70,
        rationale="Borderline confidence despite invariant match.",
    )
    result = evaluate_response(
        "The final node is printed at the end of the loop.",
        question_payload=question_payload,
        rubric_override=override,
    )

    assert result["evaluation_status"] == "human_review_required"
    assert result["human_review_required"] is True
    assert result["learner_uncertainty"] == 0.50
    assert result["question_uncertainty"] == 0.0
    assert result["evaluator_uncertainty"] == 0.30


def test_assessment_stops_cleanly_after_five_questions() -> None:
    engine = AdaptiveEngine(_sample_source())

    asked_concepts: list[str] = []
    for turn in range(5):
        decision = engine.select_next_question()
        assert decision["should_stop"] is False
        assert decision["turn_index"] == turn + 1
        asked_concepts.append(decision["concept"])
        # Terse answers trigger FOLLOWUP_REQUIRED so concepts use up to 2 turns before advancing.
        engine.submit_response("not sure")

    assert len(asked_concepts) == 5
    stop_decision = engine.select_next_question()
    assert stop_decision["should_stop"] is True
    assert stop_decision["stop_reason"] == "MAX_TURNS_REACHED"
    assert stop_decision["question"] is None
