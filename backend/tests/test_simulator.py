from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.analyzers.comprehensive_diagnostics import run_comprehensive_diagnostics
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

    assert result["status"] == "partial"
    assert result["execution_supported"] is True
    assert result["incomplete_output"] is True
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
    ("lang", "code", "expected_fn"),
    [
        (
            "c",
            "struct Node { int data; struct Node* next; };\n"
            "void traverse(struct Node* head) {\n"
            "    struct Node* temp = head;\n"
            "    while (temp->next != NULL) {\n"
            '        printf("%d", temp->data);\n'
            "        temp = temp->next;\n"
            "    }\n"
            "}\n",
            "traverse",
        ),
        (
            "cpp",
            "#include <iostream>\n"
            "int sum(int n) {\n"
            "    int total = 0;\n"
            "    for (int i = 0; i < n; i++) total += i;\n"
            "    return total;\n"
            "}\n",
            "sum",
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
            "traverse",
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
            "traverse",
        ),
        (
            "rust",
            "fn traverse(head: Option<Box<Node>>) {\n"
            "    let mut temp = head;\n"
            "    while let Some(node) = temp.next {\n"
            '        println!("{}", node.data);\n'
            "        temp = node.next;\n"
            "    }\n"
            "}\n",
            "traverse",
        ),
        (
            "go",
            "package main\n"
            'import "fmt"\n'
            "func main() {\n"
            "    arr := []int{5, 3, 8}\n"
            "    fmt.Println(arr)\n"
            "}\n",
            "main",
        ),
        (
            "typescript",
            "function greet(n: number): number {\n"
            "    let acc: number = 0;\n"
            "    for (let i = 0; i < n; i++) { acc += i; }\n"
            "    return acc;\n"
            "}\n",
            "greet",
        ),
    ],
)
def test_non_python_languages_return_static_only_with_structure(
    lang: str,
    code: str,
    expected_fn: str,
) -> None:
    result = simulate_code_execution(code, language=lang)
    assert result["status"] == "static_only"
    assert result["execution_supported"] is False
    assert result["supported_execution_languages"] == ["python"]
    assert result["language"] == lang
    assert result["final_output"] == ""
    assert result["stdout_snapshot"] == ""
    assert result["total_steps"] == 0
    assert result["steps"] == []
    assert result["truncated"] is False
    assert result["incomplete_output"] is False
    assert result["partial_trace"] is False
    assert result["needs_input"] is False
    assert result["errors_and_hints"] == []
    assert "scoped to Python" in result["status_message"]
    assert result["detected_topic"]
    report = result["code_structure_report"]
    assert report is not None
    assert any(expected_fn in fn["name"] for fn in report["functions"])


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


def test_non_python_api_endpoints_stay_static_only_and_preserve_probes(client: TestClient) -> None:
    java_bubble = (
        "import java.util.Arrays;\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {5, 3, 8, 4, 2};\n"
        "        for (int i = 0; i < arr.length - 1; i++) {\n"
        "            for (int j = 0; j < arr.length - i - 1; j++) {\n"
        "                if (arr[j] > arr[j + 1]) {\n"
        "                    int temp = arr[j];\n"
        "                    arr[j] = arr[j + 1];\n"
        "                    arr[j + 1] = temp;\n"
        "                }\n"
        "            }\n"
        "        }\n"
        '        System.out.println("Sorted array: " + Arrays.toString(arr));\n'
        "    }\n"
        "}\n"
    )
    sim_resp = client.post("/api/simulate", json={"source_code": java_bubble, "language": "java"})
    assert sim_resp.status_code == 200
    sim_body = sim_resp.json()
    assert sim_body["status"] == "static_only"
    assert sim_body["execution_supported"] is False
    assert sim_body["steps"] == []
    assert sim_body["final_output"] == ""
    assert sim_body["diagnostics"]["is_valid"] is True
    assert sim_body["detected_topic"]

    sub_res = client.post(
        "/api/submissions",
        json={
            "student_ref": "java-tester",
            "language": "java",
            "source_code": java_bubble,
        },
    )
    assert sub_res.status_code == 201
    sub_body = sub_res.json()
    sim_summary = sub_body["simulation_summary"]
    assert sim_summary["status"] == "static_only"
    assert sim_summary["execution_supported"] is False
    assert sim_summary["total_steps"] == 0
    assert sim_summary["final_output"] == ""
    assert sub_body["complexity_and_optimization"] is not None

    analyze_res = client.post(f"/api/submissions/{sub_body['id']}/analyze")
    assert analyze_res.status_code == 200
    assert len(analyze_res.json()["detected_concepts"]) >= 1


def test_python_input_and_loop_if_else_beginner_fields() -> None:
    py_input_code = (
        'name = input("Name: ")\n'
        "age = int(input())\n"
        'print(f"Hi {name}, {age + 1}")\n'
    )
    with_in = simulate_code_execution(py_input_code, language="python", stdin_input="Ada\n25")
    assert with_in["status"] == "ok"
    assert with_in["needs_input"] is False
    assert with_in["final_output"] == "Name: Hi Ada, 26\n"

    no_in = simulate_code_execution(py_input_code, language="python", stdin_input="")
    assert no_in["status"] == "needs_input"
    assert no_in["needs_input"] is True
    assert "needs input" in no_in["final_output"]

    loop_branch_code = (
        "total = 0\n"
        "for i in range(3):\n"
        "    if i % 2 == 0:\n"
        "        total += i\n"
        "    else:\n"
        "        total += 0\n"
        "print(total)\n"
    )
    lb_res = simulate_code_execution(loop_branch_code, language="python")
    assert lb_res["status"] == "ok"
    assert lb_res["final_output"] == "2\n"
    loop_steps = [s for s in lb_res["steps"] if s["loop_state"] is not None]
    assert len(loop_steps) >= 3
    assert any(s["loop_state"]["iteration"] == 1 for s in loop_steps)
    cond_steps = [s for s in lb_res["steps"] if s["flow_phase"] == "CONDITION_EVAL" and "else" in s["whats_not_happening"].lower()]
    assert len(cond_steps) >= 1


def test_java_oop_override_dispatch_static_only_classification() -> None:
    java_oop = (
        "class Employee {\n"
        "    int salary;\n"
        "    void calculateSalary() {\n"
        '        System.out.println("Calculating salary...");\n'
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
    res = simulate_code_execution(java_oop, language="java")
    assert res["status"] == "static_only"
    assert res["execution_supported"] is False
    assert res["final_output"] == ""
    assert res["steps"] == []

    report = res["code_structure_report"]
    assert report["topic_classification"] == "OOP & Polymorphism"
    fn_names = [fn["name"] for fn in report["functions"]]
    assert "Employee.calculateSalary" in fn_names
    assert "PermanentEmployee.calculateSalary" in fn_names
    assert "Main.main" in fn_names

    serialized = str(res)
    assert "_MissingValue" not in serialized
    assert "<uninitialized: new>" not in serialized


def test_c_bubble_sort_static_only_classification() -> None:
    c_bubble = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int arr[] = {5, 3, 8, 4, 2};\n"
        "    int n = sizeof(arr) / sizeof(arr[0]);\n"
        "    for (int i = 0; i < n - 1; i++) {\n"
        "        for (int j = 0; j < n - i - 1; j++) {\n"
        "            if (arr[j] > arr[j + 1]) {\n"
        "                int temp = arr[j];\n"
        "                arr[j] = arr[j + 1];\n"
        "                arr[j + 1] = temp;\n"
        "            }\n"
        "        }\n"
        "    }\n"
        '    printf("Sorted array: ");\n'
        "    for (int i = 0; i < n; i++) {\n"
        '        printf("%d ", arr[i]);\n'
        "    }\n"
        '    printf("\\n");\n'
        "    return 0;\n"
        "}\n"
    )
    diag = run_comprehensive_diagnostics(c_bubble, language="c")
    assert diag["is_valid"] is True
    assert diag["structure_summary"]["detected_topic"] == "Sorting"

    res = simulate_code_execution(c_bubble, language="c")
    assert res["status"] == "static_only"
    assert res["execution_supported"] is False
    assert res["steps"] == []
    assert res["final_output"] == ""
    assert res["detected_topic"] == "Sorting"


def test_python_bubble_sort_and_script_finished_label() -> None:
    py_bubble = (
        "arr = [5, 3, 8, 4, 2]\n"
        "n = len(arr)\n"
        "for i in range(n - 1):\n"
        "    for j in range(n - i - 1):\n"
        "        if arr[j] > arr[j + 1]:\n"
        "            arr[j], arr[j + 1] = arr[j + 1], arr[j]\n"
        "print(arr)\n"
    )
    res = simulate_code_execution(py_bubble, language="python")
    assert res["status"] == "ok"
    assert res["execution_supported"] is True
    assert res["errors_and_hints"] == []
    assert res["final_output"].strip() == "[2, 3, 4, 5, 8]"

    term_step = res["steps"][-1]
    assert term_step["flow_phase"] == "TERMINATE"
    assert term_step["call_frames"][0]["label"] == "Script finished"

    py_main = (
        "def main():\n"
        "    x = 42\n"
        "    print(x)\n\n"
        "main()\n"
    )
    main_res = simulate_code_execution(py_main, language="python")
    assert main_res["status"] == "ok"
    assert main_res["final_output"] == "42\n"
    assert main_res["steps"][-1]["call_frames"][0]["label"] == "main() finished"


def test_python_out_of_bounds_returns_error_status_and_200_api(client: TestClient) -> None:
    py_oob = "arr = [1, 2, 3]\narr[4] = 9\n"
    py_res = simulate_code_execution(py_oob, language="python")
    assert py_res["status"] == "error"
    assert py_res["execution_supported"] is True
    assert any("Out of Bounds" in err["title"] for err in py_res["errors_and_hints"])
    assert any(s["process_type"] == "STEP_ERROR" for s in py_res["steps"])
    for err in py_res["errors_and_hints"]:
        assert "`" not in err["message"]
        assert "`" not in err["fix_hint"]

    api_resp = client.post("/api/simulate", json={"source_code": py_oob, "language": "python"})
    assert api_resp.status_code == 200
    assert api_resp.json()["status"] == "error"
    assert api_resp.json()["total_steps"] >= 1


@pytest.mark.parametrize(
    "unsupported_code",
    [
        "fn = lambda x: x + 1\nprint(fn(2))\n",
        "def dec(f):\n    return f\n\n@dec\ndef f():\n    return 1\n",
        "nums = [x * 2 for x in range(3)]\nprint(nums)\n",
        "import math\nprint(math.sqrt(4))\n",
        "for i in range(2):\n    pass\nelse:\n    print('done')\n",
    ],
)
def test_python_unsupported_constructs_return_partial_not_ok(unsupported_code: str) -> None:
    res = simulate_code_execution(unsupported_code, language="python")
    assert res["status"] == "partial"
    assert res["execution_supported"] is True
    assert res["partial_trace"] is True
    assert len(res["errors_and_hints"]) >= 1
    err_steps = [s for s in res["steps"] if s["process_type"] == "STEP_ERROR"]
    assert err_steps
    for es in err_steps:
        assert "`" not in es["step_error"]["message"]
        assert "`" not in es["step_error"]["fix_hint"]


def test_python_recursive_sum_preserved_from_milestone_15() -> None:
    py_rec = (
        "def sum_n(k):\n"
        "    if k > 0:\n"
        "        return k + sum_n(k - 1)\n"
        "    else:\n"
        "        return 0\n\n"
        "result = sum_n(3)\n"
        "print(result)\n"
    )
    res = simulate_code_execution(py_rec, language="python")
    assert res["status"] == "ok"
    assert res["final_output"] == "6\n"
    all_labels = [frame["label"] for step in res["steps"] for frame in step.get("call_frames", [])]
    assert "sum_n(3) = 3 + sum_n(2)" in all_labels
    assert "sum_n(0) = 0" in all_labels
    assert "sum_n(3) = 3 + 3 = 6" in all_labels
