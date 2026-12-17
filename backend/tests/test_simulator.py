from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.execution_simulator import MAX_SIMULATION_STEPS, simulate_code_execution
from app.main import app

SAMPLE_LINKED_LIST_PATH = (
    Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    db_path = tmp_path / "simulator_test.db"
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(db_path))
    with TestClient(app) as test_client:
        yield test_client


def test_simulate_sample_linked_list_tracks_pointer_and_skips_tail() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    result = simulate_code_execution(source_code, language="python")

    assert result["status"] == "ok"
    assert result["language"] == "python"
    assert result["truncated"] is False
    assert result["final_output"] == "10\n"
    assert result["total_steps"] == len(result["steps"])

    steps = result["steps"]
    process_types = [s["process_type"] for s in steps]
    assert "FUNCTION_DEF" in process_types
    assert "FUNCTION_CALL" in process_types
    assert "CONDITION_TRUE" in process_types
    assert "CONSOLE_OUTPUT" in process_types
    assert "POINTER_ADVANCE" in process_types
    assert "CONDITION_FALSE" in process_types

    # Verify condition evaluated True first, then False on line 9.
    cond_steps = [s for s in steps if s["process_type"] in {"CONDITION_TRUE", "CONDITION_FALSE"}]
    assert [s["process_type"] for s in cond_steps] == ["CONDITION_TRUE", "CONDITION_FALSE"]
    assert all(s["line_number"] == 9 for s in cond_steps)

    # Verify temp advances from Node(10) to Node(20).
    advance_step = next(s for s in steps if s["process_type"] == "POINTER_ADVANCE")
    assert advance_step["line_number"] == 11
    assert advance_step["variables"]["temp"] == "Node(20)"
    assert advance_step["color_token"] == "emerald"
    assert any(
        n["value"] == "20" and "temp" in n["pointers"]
        for n in advance_step["linked_list_nodes"]
    )


def test_simulate_infinite_loop_stops_at_max_simulation_steps() -> None:
    infinite_code = "x = 0\nwhile True:\n    x += 1\n"
    result = simulate_code_execution(infinite_code, language="python")

    assert result["status"] == "ok"
    assert result["truncated"] is True
    assert result["total_steps"] == MAX_SIMULATION_STEPS
    assert len(result["steps"]) == MAX_SIMULATION_STEPS


def test_simulate_python_for_loop_and_conditional() -> None:
    code = (
        "total = 0\n"
        "for i in range(3):\n"
        "    if i % 2 == 0:\n"
        "        total += i\n"
        "print(total)\n"
    )
    result = simulate_code_execution(code, language="python")
    assert result["status"] == "ok"
    assert result["final_output"] == "2\n"
    assert any(s["process_type"] == "LOOP_ITERATION" for s in result["steps"])


@pytest.mark.parametrize(
    ("lang", "code"),
    [
        (
            "c",
            "struct Node { int data; struct Node* next; };\n"
            "void traverse(struct Node* head) {\n"
            "    struct Node* temp = head;\n"
            "    while (temp->next != NULL) {\n"
            "        printf(\"%d\", temp->data);\n"
            "        temp = temp->next;\n"
            "    }\n"
            "}\n",
        ),
        (
            "java",
            "class Main {\n"
            "    void traverse(Node head) {\n"
            "        Node temp = head;\n"
            "        while (temp.next != null) {\n"
            "            System.out.println(temp.data);\n"
            "            temp = temp.next;\n"
            "        }\n"
            "    }\n"
            "}\n",
        ),
        (
            "javascript",
            "function traverse(head) {\n"
            "    let temp = head;\n"
            "    while (temp.next !== null) {\n"
            "        console.log(temp.data);\n"
            "        temp = temp.next;\n"
            "    }\n"
            "}\n",
        ),
        (
            "rust",
            "fn traverse(head: Option<Box<Node>>) {\n"
            "    let mut temp = head;\n"
            "    while let Some(node) = temp.next {\n"
            "        println!(\"{}\", node.data);\n"
            "        temp = node.next;\n"
            "    }\n"
            "}\n",
        ),
    ],
)
def test_multilang_simulation_produces_line_anchored_steps(lang: str, code: str) -> None:
    result = simulate_code_execution(code, language=lang)
    assert result["status"] == "ok"
    assert result["language"] == lang
    assert result["final_output"] == "10\n"
    assert result["total_steps"] >= 5
    assert all(1 <= s["line_number"] <= len(code.splitlines()) for s in result["steps"])
    assert any(s["process_type"] == "POINTER_ADVANCE" for s in result["steps"])


def test_simulate_api_endpoint_valid_and_syntax_error(client: TestClient) -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    ok_resp = client.post(
        "/api/simulate",
        json={"source_code": source_code, "language": "python"},
    )
    assert ok_resp.status_code == 200
    data = ok_resp.json()
    assert data["status"] == "ok"
    assert data["final_output"] == "10\n"
    assert len(data["steps"]) > 0

    bad_resp = client.post(
        "/api/simulate",
        json={"source_code": "def broken(:\n    pass\n", "language": "python"},
    )
    assert bad_resp.status_code == 400
    detail = bad_resp.json()["detail"]
    assert detail["status"] == "error"
    assert detail["line"] == 1


def test_linked_list_emits_explicit_control_flow_and_structure_report() -> None:
    source_code = SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")
    result = simulate_code_execution(source_code, language="python")

    assert result["status"] == "ok"
    report = result["code_structure_report"]
    assert report is not None
    assert report["topic_classification"] == "Linked List Traversal"
    assert any(fn["name"] == "traverse" for fn in report["functions"])
    assert len(report["loops"]) == 1
    assert report["loops"][0]["condition"] == "temp.next is not None"

    steps = result["steps"]
    phases = [s["flow_phase"] for s in steps]
    assert "INITIALIZE" in phases
    assert "CONDITION_EVAL" in phases
    assert "LOOP_BACK" in phases
    assert "RETURN" in phases
    assert phases[-1] == "TERMINATE"
    assert steps[-1]["next_line_number"] is None
    for idx in range(len(steps) - 1):
        assert steps[idx]["next_line_number"] == steps[idx + 1]["line_number"]

    cond_steps = [s for s in steps if s["flow_phase"] == "CONDITION_EVAL"]
    assert cond_steps[0]["condition_expression"] == "temp.next is not None"
    assert cond_steps[0]["condition_result"] == "TRUE"
    assert cond_steps[-1]["condition_result"] == "FALSE"


def test_recursive_factorial_tracks_recursive_calls_and_structure_report() -> None:
    code = (
        "def factorial(n):\n"
        "    if n <= 1:\n"
        "        return 1\n"
        "    return n * factorial(n - 1)\n\n"
        "res = factorial(4)\n"
        "print(res)\n"
    )
    result = simulate_code_execution(code, language="python")
    assert result["status"] == "ok"
    assert result["final_output"] == "24\n"

    report = result["code_structure_report"]
    assert report["topic_classification"] == "Recursion"
    assert any(c["expression"] == "n <= 1" for c in report["conditions"])

    phases = [s["flow_phase"] for s in result["steps"]]
    assert "INITIALIZE" in phases
    assert "RECURSIVE_CALL" in phases
    assert "CONDITION_EVAL" in phases
    assert "RETURN" in phases


def test_binary_search_and_bubble_sort_simulation() -> None:
    binary_search_code = (
        "def binary_search(arr, target):\n"
        "    low = 0\n"
        "    high = len(arr) - 1\n"
        "    while low <= high:\n"
        "        mid = (low + high) // 2\n"
        "        if arr[mid] == target:\n"
        "            return mid\n"
        "        elif arr[mid] < target:\n"
        "            low = mid + 1\n"
        "        else:\n"
        "            high = mid - 1\n"
        "    return -1\n\n"
        "print(binary_search([2, 5, 8, 12, 16, 23], 16))\n"
    )
    bs_res = simulate_code_execution(binary_search_code, language="python")
    assert bs_res["status"] == "ok"
    assert bs_res["final_output"] == "4\n"
    assert bs_res["code_structure_report"]["topic_classification"] == "Searching / Sorting"
    assert any(
        s["flow_phase"] == "CONDITION_EVAL" and s["condition_expression"] == "low <= high"
        for s in bs_res["steps"]
    )
    assert any(s["flow_phase"] == "LOOP_BACK" for s in bs_res["steps"])

    bubble_code = (
        "def bubble_sort(arr):\n"
        "    n = len(arr)\n"
        "    for i in range(n - 1):\n"
        "        for j in range(n - 1 - i):\n"
        "            if arr[j] > arr[j + 1]:\n"
        "                arr[j], arr[j + 1] = arr[j + 1], arr[j]\n"
        "    return arr\n\n"
        "print(bubble_sort([5, 2, 8, 1]))\n"
    )
    sort_res = simulate_code_execution(bubble_code, language="python")
    assert sort_res["status"] == "ok"
    assert sort_res["final_output"] == "[1, 2, 5, 8]\n"
    assert sort_res["code_structure_report"]["topic_classification"] == "Searching / Sorting"


def test_c_hello_world_emits_ordered_steps_and_stdout(client: TestClient) -> None:
    c_code = (
        "#include<stdio.h>\n"
        "int main(){\n"
        '    printf("Hello World");\n'
        "    return 0;\n"
        "}\n"
    )
    res = simulate_code_execution(c_code, language="c")

    assert res["status"] == "ok"
    assert res["total_steps"] >= 4
    assert "Hello World" in res["final_output"]
    phases = [s["flow_phase"] for s in res["steps"]]
    assert "INITIALIZE" in phases
    assert "FUNCTION_CALL" in phases
    assert "RETURN" in phases
    assert "TERMINATE" in phases
    assert any(s["process_type"] == "CONSOLE_OUTPUT" for s in res["steps"])

    # Also verify POST /api/submissions attaches simulation_summary with final_output & total_steps.
    sub_res = client.post(
        "/api/submissions",
        json={
            "student_ref": "c-tester",
            "language": "c",
            "source_code": c_code,
        },
    )
    assert sub_res.status_code == 201
    sim_summary = sub_res.json()["simulation_summary"]
    assert sim_summary is not None
    assert "Hello World" in sim_summary["final_output"]
    assert sim_summary["total_steps"] >= 4


