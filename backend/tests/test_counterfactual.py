import ast
from pathlib import Path

import pytest

from app.analyzers.concept_detector import extract_code_evidence
from app.engine.counterfactual import generate_grounded_question
from app.engine.evidence_graph import build_evidence_graph

SAMPLE_LINKED_LIST_PATH = (
    Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"
)


def test_ll_predict_01_on_sample_linked_list() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    evidence_report = extract_code_evidence(source_code)
    ll_item = evidence_report["evidence"]["linked_list_traversal"][0]

    result = generate_grounded_question(
        source_code=source_code,
        evidence_item=ll_item,
        template_id="LL_PREDICT_01",
    )

    assert result["template_id"] == "LL_PREDICT_01"
    assert result["question_type"] == "predict"
    assert result["mutated_code"] is not None
    assert "while temp is not None:" in result["mutated_code"]
    assert "while temp.next is not None:" not in result["mutated_code"]
    ast.parse(result["mutated_code"])

    invariant_ids = [inv["id"] for inv in result["rubric_invariants"]]
    assert invariant_ids == ["INV_1", "INV_2", "INV_3"]
    assert result["followup_trace_prompt"] is not None
    assert "[10] -> [20] -> None" in result["followup_trace_prompt"]
    assert result["visual_trace"] == {"type": "LINKED_LIST", "nodes": ["10", "20", "None"]}
    assert result["source_span"] == {"start_line": 9, "end_line": 11}


@pytest.mark.parametrize(
    "condition",
    [
        "while temp.next != None:",
        "while temp.next:",
    ],
)
def test_ll_predict_01_handles_alternative_pointer_conditions(condition: str) -> None:
    source_code = (
        "def traverse(head):\n"
        "    temp = head\n"
        f"    {condition}\n"
        "        print(temp.data)\n"
        "        temp = temp.next\n"
    )
    ll_item = extract_code_evidence(source_code)["evidence"]["linked_list_traversal"][0]
    result = generate_grounded_question(source_code, ll_item, template_id="LL_PREDICT_01")

    assert result["mutated_code"] is not None
    assert "while temp is not None:" in result["mutated_code"]
    ast.parse(result["mutated_code"])


def test_ll_debug_01_removes_pointer_advancement() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    ll_item = extract_code_evidence(source_code)["evidence"]["linked_list_traversal"][0]

    result = generate_grounded_question(
        source_code=source_code,
        evidence_item=ll_item,
        template_id="LL_DEBUG_01",
    )

    assert result["template_id"] == "LL_DEBUG_01"
    assert result["question_type"] == "debug"
    assert result["mutated_code"] is not None
    assert "temp = temp.next" not in result["mutated_code"]
    assert "print(temp.data)" in result["mutated_code"]
    ast.parse(result["mutated_code"])


def test_loop_predict_01_mutates_range_len_minus_one() -> None:
    source_code = (
        "def check_pairs(nums):\n"
        "    for i in range(len(nums) - 1):\n"
        "        print(nums[i], nums[i + 1])\n"
    )
    evidence_item = {
        "concept": "loops",
        "start_line": 2,
        "end_line": 3,
        "snippet": "    for i in range(len(nums) - 1):\n        print(nums[i], nums[i + 1])",
        "metadata": {"loop_type": "for", "seq": "nums"},
    }

    result = generate_grounded_question(
        source_code=source_code,
        evidence_item=evidence_item,
        template_id="LOOP_PREDICT_01",
    )

    assert result["mutated_code"] is not None
    assert "range(len(nums))" in result["mutated_code"]
    assert "len(nums) - 1" not in result["mutated_code"]
    ast.parse(result["mutated_code"])


def test_rejects_duplicate_template_id_in_previous_template_ids() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    ll_item = extract_code_evidence(source_code)["evidence"]["linked_list_traversal"][0]

    with pytest.raises(ValueError, match="already used"):
        generate_grounded_question(
            source_code=source_code,
            evidence_item=ll_item,
            template_id="LL_PREDICT_01",
            previous_template_ids=["LL_PREDICT_01"],
        )


def test_rejects_missing_evidence_or_missing_variable_bindings() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="Missing required AST evidence"):
        generate_grounded_question(
            source_code=source_code,
            evidence_item={},
            template_id="LL_PREDICT_01",
        )

    incomplete_item = {
        "concept": "linked_list_traversal",
        "start_line": 9,
        "end_line": 11,
        "snippet": "    while temp.next is not None:\n        print(temp.data)\n        temp = temp.next",
        "metadata": {},
    }
    with pytest.raises(ValueError, match="Missing required variable bindings"):
        generate_grounded_question(
            source_code=source_code,
            evidence_item=incomplete_item,
            template_id="LL_PREDICT_01",
        )


def test_evidence_graph_links_findings_to_exact_code_spans() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    report = extract_code_evidence(source_code)
    ll_item = report["evidence"]["linked_list_traversal"][0]
    probe = generate_grounded_question(source_code, ll_item, template_id="LL_PREDICT_01")

    evidence_list = [
        {
            "concept": "linked_list_traversal",
            "start_line": ll_item["start_line"],
            "end_line": ll_item["end_line"],
            "snippet": ll_item["snippet"],
            "metadata": {
                "pointer_variable": ll_item["pointer_variable"],
                "next_attribute": ll_item["next_attribute"],
            },
        }
    ]
    events = [
        {
            "template_id": probe["template_id"],
            "concept": probe["concept"],
            "question_type": probe["question_type"],
            "prompt": probe["prompt"],
            "source_span": probe["source_span"],
            "student_response": "It prints 20 too and temp becomes None.",
            "rubric_results": [
                {"id": "INV_1", "status": "SATISFIED", "description": "Prints final node"},
                {"id": "INV_2", "status": "SATISFIED", "description": "Exits with temp == None"},
                {"id": "INV_3", "status": "MISSES", "description": "Empty list safety"},
            ],
            "evaluation_status": "PARTIAL",
            "evaluator_confidence": 0.88,
            "human_review_required": False,
        }
    ]

    graph = build_evidence_graph(submission_id=1, evidence=evidence_list, events=events)

    assert graph["submission_id"] == 1
    assert graph["traceability_complete"] is True

    node_types = {n["node_type"] for n in graph["nodes"]}
    assert node_types == {
        "CODE_SPAN",
        "CONCEPT",
        "COUNTERFACTUAL_PROBE",
        "STUDENT_RESPONSE",
        "RUBRIC_CRITERION",
        "FINDING",
    }

    span_nodes = [n for n in graph["nodes"] if n["node_type"] == "CODE_SPAN"]
    assert len(span_nodes) == 1
    assert span_nodes[0]["start_line"] == 9
    assert span_nodes[0]["end_line"] == 11

    finding_nodes = [n for n in graph["nodes"] if n["node_type"] == "FINDING"]
    assert len(finding_nodes) == 1
    assert finding_nodes[0]["evaluation_status"] == "PARTIAL"
    assert finding_nodes[0]["evaluator_confidence"] == 0.88
    assert finding_nodes[0]["human_review_required"] is False


def test_evidence_graph_detects_incomplete_traceability_when_span_missing() -> None:
    events = [
        {
            "template_id": "LL_PREDICT_01",
            "concept": "linked_list_traversal",
            "question_type": "predict",
            "student_response": "Some answer",
            "rubric_results": [{"id": "INV_1", "status": "MISSES"}],
            "evaluation_status": "NEEDS_REVIEW",
            "evaluator_confidence": 0.5,
            "human_review_required": True,
        }
    ]

    graph = build_evidence_graph(submission_id=42, evidence=[], events=events)
    assert graph["traceability_complete"] is False
