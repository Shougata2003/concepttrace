from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.analyzers.concept_detector import extract_code_evidence
from app.analyzers.multilang_analyzer import (
    SUPPORTED_LANGUAGES,
    analyze_source_code,
    get_ts_parser,
)
from app.core.security import MAX_AST_DEPTH, MAX_AST_NODES
from app.engine.counterfactual import generate_grounded_question
from app.main import app

SAMPLES: dict[str, dict[str, object]] = {
    "c": {
        "code": (
            "struct Node { int data; struct Node* next; };\n"
            "void traverse(struct Node* head) {\n"
            "    struct Node* temp = head;\n"
            "    while (temp->next != NULL) {\n"
            "        printf(\"%d\", temp->data);\n"
            "        temp = temp->next;\n"
            "    }\n"
            "}\n"
        ),
        "span": (4, 7),
        "expected_mutation": "while (temp != NULL)",
        "template_id": "C_LL_PREDICT_01",
        "good_answer": (
            "The final node data is printed instead of skipped, the loop exits with "
            "temp == NULL, and an empty list head == NULL runs safely without a Segmentation fault."
        ),
    },
    "cpp": {
        "code": (
            "struct Node { int data; Node* next; };\n"
            "void traverse(Node* head) {\n"
            "    Node* temp = head;\n"
            "    while (temp->next != nullptr) {\n"
            "        temp = temp->next;\n"
            "    }\n"
            "}\n"
        ),
        "span": (4, 6),
        "expected_mutation": "while (temp != nullptr)",
        "template_id": "CPP_LL_PREDICT_01",
        "good_answer": (
            "The final node is printed instead of skipped, temp exits at nullptr, "
            "and an empty list head == nullptr runs safely without a Segmentation fault."
        ),
    },
    "java": {
        "code": (
            "class Main {\n"
            "    void traverse(Node head) {\n"
            "        Node temp = head;\n"
            "        while (temp.next != null) {\n"
            "            System.out.println(temp.data);\n"
            "            temp = temp.next;\n"
            "        }\n"
            "    }\n"
            "}\n"
        ),
        "span": (4, 7),
        "expected_mutation": "while (temp != null)",
        "template_id": "JAVA_LL_PREDICT_01",
        "good_answer": (
            "It prints the final node too, exits with temp == null, and an empty list "
            "head == null runs safely without a NullPointerException."
        ),
    },
    "javascript": {
        "code": (
            "function traverse(head) {\n"
            "    let temp = head;\n"
            "    while (temp.next !== null) {\n"
            "        console.log(temp.data);\n"
            "        temp = temp.next;\n"
            "    }\n"
            "}\n"
        ),
        "span": (3, 6),
        "expected_mutation": "while (temp !== null)",
        "template_id": "JS_LL_PREDICT_01",
        "good_answer": (
            "It prints the final node too, exits with temp === null, and an empty list "
            "head = null runs safely without a TypeError."
        ),
    },
    "typescript": {
        "code": (
            "function traverse(head: Node | null): void {\n"
            "    let temp = head;\n"
            "    while (temp.next !== null) {\n"
            "        console.log(temp.data);\n"
            "        temp = temp.next;\n"
            "    }\n"
            "}\n"
        ),
        "span": (3, 6),
        "expected_mutation": "while (temp !== null)",
        "template_id": "TS_LL_PREDICT_01",
        "good_answer": (
            "It prints the final node too, exits with temp === null, and an empty list "
            "head = null runs safely without a TypeError."
        ),
    },
    "rust": {
        "code": (
            "fn traverse(head: Option<Box<Node>>) {\n"
            "    let mut temp = head;\n"
            "    while let Some(node) = temp.next {\n"
            "        println!(\"{}\", node.data);\n"
            "        temp = node.next;\n"
            "    }\n"
            "}\n"
        ),
        "span": (3, 6),
        "expected_mutation": "while let Some(node) = temp",
        "template_id": "RUST_LL_PREDICT_01",
        "good_answer": (
            "All nodes including the head and final node are visited, temp ends as None, "
            "and an empty list Option::None exits safely without a panic."
        ),
    },
    "go": {
        "code": (
            "package main\n"
            "func traverse(head *Node) {\n"
            "    temp := head\n"
            "    for temp.Next != nil {\n"
            "        println(temp.Data)\n"
            "        temp = temp.Next\n"
            "    }\n"
            "}\n"
        ),
        "span": (4, 7),
        "expected_mutation": "for temp != nil",
        "template_id": "GO_LL_PREDICT_01",
        "good_answer": (
            "The final node is printed instead of skipped, temp exits as nil, "
            "and an empty list head == nil runs safely without a panic."
        ),
    },
}


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    db_path = tmp_path / "multilang_test.db"
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(db_path))
    with TestClient(app) as test_client:
        yield test_client


def test_supported_languages_list() -> None:
    assert SUPPORTED_LANGUAGES == [
        "python",
        "c",
        "cpp",
        "java",
        "javascript",
        "rust",
        "go",
        "typescript",
    ]


@pytest.mark.parametrize("lang", ["c", "cpp", "java", "javascript", "rust", "go", "typescript"])
def test_multilang_evidence_extraction_and_counterfactual_mutation(lang: str) -> None:
    sample = SAMPLES[lang]
    code = str(sample["code"])
    expected_span = sample["span"]

    report = extract_code_evidence(code, language=lang)
    assert report["status"] == "ok"
    assert set(report["concepts"]) == {"linked_list_traversal", "loops", "functions"}

    traversal = report["evidence"]["linked_list_traversal"][0]
    assert (traversal["start_line"], traversal["end_line"]) == expected_span
    assert traversal["pointer_variable"] == "temp"
    assert traversal["advances_pointer"] is True

    probe = generate_grounded_question(
        source_code=code,
        evidence_item=traversal,
        language=lang,
    )
    assert probe["template_id"] == sample["template_id"]
    assert probe["mutated_code"] is not None
    assert str(sample["expected_mutation"]) in probe["mutated_code"]

    # Mutated snippet must re-parse with zero Tree-sitter syntax errors.
    re_tree = get_ts_parser(lang).parse(probe["mutated_code"].encode("utf-8"))
    assert re_tree.root_node.has_error is False


@pytest.mark.parametrize(
    ("lang", "bad_code", "expected_line"),
    [
        ("c", "int main() {\n    int x = ;\n}\n", 2),
        ("java", "class A {\n    void f( {\n    }\n}\n", 2),
        ("javascript", "function f() {\n    const x = ;\n}\n", 2),
        ("rust", "fn f() {\n    let x = ;\n}\n", 2),
        ("go", "package main\nfunc f() {\n    x :=\n}\n", 3),
    ],
)
def test_multilang_syntax_error_detection(
    lang: str,
    bad_code: str,
    expected_line: int,
) -> None:
    analysis = analyze_source_code(bad_code, language=lang)
    assert analysis["status"] == "syntax_error"
    assert analysis["line"] == expected_line
    assert analysis["tree"] is None


def test_multilang_cst_depth_and_node_caps() -> None:
    deep_js = ("(" * (MAX_AST_DEPTH + 10)) + "1" + (")" * (MAX_AST_DEPTH + 10)) + ";"
    depth_res = analyze_source_code(deep_js, language="javascript")
    assert depth_res["status"] == "validation_error"
    assert "depth" in depth_res["message"].lower()

    many_items = ", ".join(["1"] * (MAX_AST_NODES // 2 + 100))
    wide_js = f"const arr = [{many_items}];"
    nodes_res = analyze_source_code(wide_js, language="javascript")
    assert nodes_res["status"] == "validation_error"
    assert "node count" in nodes_res["message"].lower()


@pytest.mark.parametrize("lang", ["c", "cpp", "java", "javascript", "rust", "go", "typescript"])
def test_end_to_end_api_assessment_across_languages(
    client: TestClient,
    lang: str,
) -> None:
    sample = SAMPLES[lang]
    sub_resp = client.post(
        "/api/submissions",
        json={
            "student_ref": f"student_{lang}",
            "language": lang.upper(),
            "source_code": str(sample["code"]),
        },
    )
    assert sub_resp.status_code == 201
    assert sub_resp.json()["language"] == lang
    sub_id = sub_resp.json()["id"]

    analyze_resp = client.post(f"/api/submissions/{sub_id}/analyze")
    assert analyze_resp.status_code == 200
    assessment_id = analyze_resp.json()["assessment_id"]
    assert "linked_list_traversal" in analyze_resp.json()["detected_concepts"]

    q1 = client.post(f"/api/assessments/{assessment_id}/start").json()
    assert q1["template_id"] == sample["template_id"]
    assert str(sample["expected_mutation"]) in q1["mutated_code"]

    ans_resp = client.post(
        f"/api/assessments/{assessment_id}/answer",
        json={"event_id": q1["event_id"], "answer": str(sample["good_answer"])},
    )
    assert ans_resp.status_code == 200
    ans_data = ans_resp.json()
    assert ans_data["evaluation_status"] == "demonstrated"
    assert ans_data["updated_uncertainty"] == 0.10
    assert len(ans_data["checking_trace"]) == 4
    assert ans_data["checking_trace"][0].startswith("[1] Syntax & AST Bounds Verified")
    assert ans_data["checking_trace"][1].startswith("[2] Target Invariants Checked")
    assert ans_data["checking_trace"][2].startswith("[3] Causal & Edge-Case Audit")
    assert ans_data["checking_trace"][3].startswith("[4] Uncertainty & Verdict Calibrated")

    report = client.get(f"/api/reports/{assessment_id}").json()
    assert report["evidence_graph"]["traceability_complete"] is True


def test_java_oop_void_override_selects_oop_probe_not_return_loop_probe(client: TestClient) -> None:
    java_oop = (
        "class Employee {\n"
        "    int salary;\n"
        "    void calculateSalary() {\n"
        '        System.out.println("Base");\n'
        "    }\n"
        "}\n"
        "class PermanentEmployee extends Employee {\n"
        "    int basicSalary = 30000;\n"
        "    int allowance = 10000;\n"
        "    @Override\n"
        "    void calculateSalary() {\n"
        "        salary = basicSalary + allowance;\n"
        '        System.out.println("Permanent Employee Salary: " + salary);\n'
        "    }\n"
        "}\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        Employee emp = new PermanentEmployee();\n"
        "        emp.calculateSalary();\n"
        "    }\n"
        "}\n"
    )
    sub_resp = client.post(
        "/api/submissions",
        json={"student_ref": "student_java_oop", "language": "java", "source_code": java_oop},
    )
    assert sub_resp.status_code == 201
    sub_id = sub_resp.json()["id"]
    diag = sub_resp.json()["diagnostics"]
    assert diag["is_valid"] is True
    assert diag["structure_summary"]["topic_classification"] == "OOP & Polymorphism"

    analyze_resp = client.post(f"/api/submissions/{sub_id}/analyze")
    assert analyze_resp.status_code == 200
    assessment_id = analyze_resp.json()["assessment_id"]

    q1 = client.post(f"/api/assessments/{assessment_id}/start").json()
    assert q1["template_id"] == "FUNC_OOP_OVERRIDE_01"
    assert "moved inside a loop" not in q1["question"].lower()
    assert q1["source_span"] is not None
    assert q1["source_span"]["start_line"] >= 1

