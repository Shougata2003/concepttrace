from pathlib import Path

import pytest

from app.analyzers.concept_detector import detect_concepts, extract_code_evidence

SAMPLE_LINKED_LIST_PATH = (
    Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"
)


def test_loop_detection() -> None:
    code = (
        "total = 0\n"
        "for i in range(5):\n"
        "    total += i\n"
        "while total > 0:\n"
        "    total -= 1\n"
    )
    concepts = detect_concepts(code)
    evidence_report = extract_code_evidence(code)

    assert "loops" in concepts
    assert "functions" not in concepts
    assert "linked_list_traversal" not in concepts

    loop_items = evidence_report["evidence"]["loops"]
    assert [item["loop_type"] for item in loop_items] == ["for", "while"]
    assert loop_items[0]["start_line"] == 2
    assert loop_items[0]["end_line"] == 3
    assert loop_items[1]["start_line"] == 4
    assert loop_items[1]["end_line"] == 5


def test_comment_only_input_returns_zero_concepts() -> None:
    code = "# This file only has comments\n# No executable constructs here\n"
    concepts = detect_concepts(code)
    report = extract_code_evidence(code)

    assert report["status"] == "ok"
    assert concepts == []
    assert report["concepts"] == []
    assert report["evidence"] == {}


def test_does_not_invent_concepts_for_plain_assignments() -> None:
    code = "x = 10\nif x > 5:\n    y = x * 2\n"
    assert detect_concepts(code) == []


@pytest.mark.parametrize(
    "condition",
    [
        "while temp.next is not None:",
        "while temp.next != None:",
        "while temp.next:",
    ],
)
def test_linked_list_traversal_pointer_variants(condition: str) -> None:
    code = (
        "def walk(head):\n"
        "    temp = head\n"
        f"    {condition}\n"
        "        temp = temp.next\n"
    )
    report = extract_code_evidence(code)

    assert "linked_list_traversal" in report["concepts"]
    traversal = report["evidence"]["linked_list_traversal"][0]
    assert traversal["pointer_variable"] == "temp"
    assert traversal["next_attribute"] == "next"
    assert traversal["advances_pointer"] is True
    assert traversal["start_line"] == 3
    assert traversal["end_line"] == 4
    assert traversal["confidence"] >= 0.9


def test_linked_list_traversal_without_pointer_advancement() -> None:
    code = (
        "def stuck(head):\n"
        "    temp = head\n"
        "    while temp.next is not None:\n"
        "        print(temp.data)\n"
    )
    report = extract_code_evidence(code)
    traversal = report["evidence"]["linked_list_traversal"][0]

    assert traversal["pointer_variable"] == "temp"
    assert traversal["next_attribute"] == "next"
    assert traversal["advances_pointer"] is False
    assert traversal["confidence"] < 0.9


def test_exact_line_span_extraction_on_sample_linked_list() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    report = extract_code_evidence(source_code)

    assert report["status"] == "ok"
    assert set(report["concepts"]) == {"linked_list_traversal", "loops", "functions"}

    functions = report["evidence"]["functions"]
    assert [(f["name"], f["start_line"], f["end_line"]) for f in functions] == [
        ("__init__", 2, 4),
        ("traverse", 7, 11),
    ]

    loops = report["evidence"]["loops"]
    assert len(loops) == 1
    assert loops[0]["loop_type"] == "while"
    assert loops[0]["start_line"] == 9
    assert loops[0]["end_line"] == 11

    traversals = report["evidence"]["linked_list_traversal"]
    assert len(traversals) == 1
    traversal = traversals[0]
    assert traversal["pointer_variable"] == "temp"
    assert traversal["next_attribute"] == "next"
    assert traversal["advances_pointer"] is True
    assert traversal["start_line"] == 9
    assert traversal["end_line"] == 11
    assert traversal["snippet"] == (
        "    while temp.next is not None:\n"
        "        print(temp.data)\n"
        "        temp = temp.next"
    )
