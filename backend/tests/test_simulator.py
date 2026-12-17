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


def test_c_scanf_sum_with_and_without_stdin(client: TestClient) -> None:
    c_code = (
        "#include <stdio.h>\n\n"
        "int main(void) {\n"
        "    int a, b;\n\n"
        '    printf("Enter two integers: ");\n'
        '    scanf("%d %d", &a, &b);\n\n'
        '    printf("Sum = %d\\n", a + b);\n\n'
        "    return 0;\n"
        "}\n"
    )

    with_input = simulate_code_execution(c_code, language="c", stdin_input="5 7")
    assert with_input["status"] == "ok"
    assert with_input["needs_input"] is False
    assert with_input["final_output"] == "Enter two integers: Sum = 12\n"
    assert "Sum = ab" not in with_input["final_output"]

    step_lines = {s["line_number"] for s in with_input["steps"]}
    assert 4 in step_lines  # int a, b;
    assert 7 in step_lines  # scanf("%d %d", &a, &b);

    decl_step = next(s for s in with_input["steps"] if s["line_number"] == 4)
    assert decl_step["process_type"] == "DECLARE"
    assert decl_step["variables"]["a"] == "uninitialized"
    assert decl_step["variables"]["b"] == "uninitialized"
    assert decl_step["whats_not_happening"]

    scanf_step = next(s for s in with_input["steps"] if s["line_number"] == 7)
    assert scanf_step["process_type"] == "INPUT_READ"
    assert scanf_step["variables"]["a"] == "5"
    assert scanf_step["variables"]["b"] == "7"
    assert set(scanf_step["changed_variables"]) == {"a", "b"}

    inits = with_input["code_structure_report"]["initializations"]
    declared_vars = [v for item in inits for v in item["variables"]]
    assert "a" in declared_vars
    assert "b" in declared_vars

    # Without stdin_input: must mark needs_input=True and never emit "Sum = ab".
    without_input = simulate_code_execution(c_code, language="c", stdin_input="")
    assert without_input["status"] == "ok"
    assert without_input["needs_input"] is True
    assert "Sum = ab" not in without_input["final_output"]
    wait_step = next(s for s in without_input["steps"] if s["line_number"] == 7)
    assert "waits" in wait_step["beginner_note"].lower() or "pause" in wait_step["beginner_note"].lower()
    assert wait_step["whats_not_happening"]

    # Verify /api/simulate accepts stdin_input.
    api_resp = client.post(
        "/api/simulate",
        json={"source_code": c_code, "language": "c", "stdin_input": "5 7"},
    )
    assert api_resp.status_code == 200
    assert api_resp.json()["final_output"] == "Enter two integers: Sum = 12\n"


def test_c_scanf_missing_ampersand_emits_step_error() -> None:
    bad_scanf = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int a;\n"
        '    scanf("%d", a);\n'
        "    return 0;\n"
        "}\n"
    )
    res = simulate_code_execution(bad_scanf, language="c", stdin_input="10")
    assert res["status"] == "ok"
    assert len(res["errors_and_hints"]) >= 1
    scanf_step = next(s for s in res["steps"] if s["line_number"] == 4)
    assert scanf_step["step_error"] is not None
    assert "&a" in scanf_step["step_error"]["fix_hint"]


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
    assert no_in["status"] == "ok"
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


def test_c_recursive_sum_emits_indented_call_frames_and_unwinding() -> None:
    c_rec = (
        "int sum(int k) {\n"
        "  if (k > 0) {\n"
        "    return k + sum(k - 1);\n"
        "  } else {\n"
        "    return 0;\n"
        "  }\n"
        "}\n"
        "int main() {\n"
        "  int result = sum(3);\n"
        '  printf("%d", result);\n'
        "  return 0;\n"
        "}\n"
    )
    res = simulate_code_execution(c_rec, language="c")

    assert res["status"] == "ok"
    assert res["final_output"] == "6"

    all_labels = [
        frame["label"]
        for step in res["steps"]
        for frame in step.get("call_frames", [])
    ]
    for expected in (
        "sum(3) = 3 + sum(2)",
        "sum(2) = 2 + sum(1)",
        "sum(1) = 1 + sum(0)",
        "sum(0) = 0",
        "sum(1) = 1 + 0 = 1",
        "sum(2) = 2 + 1 = 3",
        "sum(3) = 3 + 3 = 6",
    ):
        assert expected in all_labels, f"Missing expected call frame: {expected}"

    # Verify ordered progression of push -> base_case -> unwind labels.
    assert all_labels.index("sum(3) = 3 + sum(2)") < all_labels.index("sum(0) = 0")
    assert all_labels.index("sum(0) = 0") < all_labels.index("sum(3) = 3 + 3 = 6")

    base_step = next(
        s
        for s in res["steps"]
        if any(f["label"] == "sum(0) = 0" and f["state"] == "base_case" for f in s["call_frames"])
    )
    assert "halting condition" in base_step["beginner_note"].lower()
    assert "`0`" in base_step["beginner_note"]

    expand_step = next(
        s
        for s in res["steps"]
        if any(f["label"] == "sum(3) = 3 + sum(2)" and f["state"] == "active" for f in s["call_frames"])
    )
    assert "`3 > 0`" in expand_step["beginner_note"]
    assert "`sum(2)`" in expand_step["beginner_note"]


def test_python_recursive_sum_emits_call_frames_and_unwinds() -> None:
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

    all_labels = [
        frame["label"]
        for step in res["steps"]
        for frame in step.get("call_frames", [])
    ]
    for expected in (
        "sum_n(3) = 3 + sum_n(2)",
        "sum_n(2) = 2 + sum_n(1)",
        "sum_n(1) = 1 + sum_n(0)",
        "sum_n(0) = 0",
        "sum_n(1) = 1 + 0 = 1",
        "sum_n(2) = 2 + 1 = 3",
        "sum_n(3) = 3 + 3 = 6",
    ):
        assert expected in all_labels, f"Missing expected Python call frame: {expected}"


def test_java_oop_override_dispatch_prevents_sentinel_leak_and_classifies_accurately() -> None:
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
    assert res["status"] == "ok"
    assert res["final_output"] == "Permanent Employee Salary: 40000\n"

    report = res["code_structure_report"]
    assert report["topic_classification"] == "OOP & Polymorphism"
    fn_names = [fn["name"] for fn in report["functions"]]
    assert "Employee.calculateSalary" in fn_names
    assert "PermanentEmployee.calculateSalary" in fn_names
    assert "Main.main" in fn_names

    serialized = str(res)
    assert "_MissingValue" not in serialized
    assert "<uninitialized: new>" not in serialized

    assert any(s.get("timeline_tag") == "New Obj" for s in res["steps"])
    assert any(s.get("timeline_tag") == "Override" for s in res["steps"])
    assert any(s["variables"].get("emp") == "PermanentEmployee instance (ref: Employee)" for s in res["steps"])


def test_c_bubble_sort_array_literals_swaps_and_clean_stdout() -> None:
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
    assert res["status"] == "ok"
    assert res["errors_and_hints"] == []
    assert "<uninitialized:" not in str(res)
    assert "Sorted array: 2 3 4 5 8" in res["final_output"]
    assert res["incomplete_output"] is False

    # Confirm arr progressively mutates during sorting steps
    arr_snapshots = [s["variables"].get("arr") for s in res["steps"] if "arr" in s["variables"]]
    assert "[5, 3, 8, 4, 2]" in arr_snapshots
    assert "[3, 5, 8, 4, 2]" in arr_snapshots
    assert "[2, 3, 4, 5, 8]" in arr_snapshots


@pytest.mark.parametrize(
    ("lang", "code", "expected_sub"),
    [
        (
            "python",
            "arr = [5, 3, 8, 4, 2]\n"
            "n = len(arr)\n"
            "for i in range(n - 1):\n"
            "    for j in range(n - i - 1):\n"
            "        if arr[j] > arr[j + 1]:\n"
            "            arr[j], arr[j + 1] = arr[j + 1], arr[j]\n"
            "for x in arr:\n"
            "    print(x, end=' ')\n",
            "2 3 4 5 8",
        ),
        (
            "java",
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            "        int[] arr = {5, 3, 8, 4, 2};\n"
            "        int n = arr.length;\n"
            "        for (int i = 0; i < n - 1; i++) {\n"
            "            for (int j = 0; j < n - i - 1; j++) {\n"
            "                if (arr[j] > arr[j + 1]) {\n"
            "                    int temp = arr[j];\n"
            "                    arr[j] = arr[j + 1];\n"
            "                    arr[j + 1] = temp;\n"
            "                }\n"
            "            }\n"
            "        }\n"
            "        for (int i = 0; i < n; i++) {\n"
            '            System.out.print(arr[i] + " ");\n'
            "        }\n"
            "    }\n"
            "}\n",
            "2 3 4 5 8",
        ),
        (
            "javascript",
            "let arr = [5, 3, 8, 4, 2];\n"
            "let n = arr.length;\n"
            "for (let i = 0; i < n - 1; i++) {\n"
            "    for (let j = 0; j < n - i - 1; j++) {\n"
            "        if (arr[j] > arr[j + 1]) {\n"
            "            let temp = arr[j];\n"
            "            arr[j] = arr[j + 1];\n"
            "            arr[j + 1] = temp;\n"
            "        }\n"
            "    }\n"
            "}\n"
            "console.log(arr);\n",
            "[2, 3, 4, 5, 8]",
        ),
        (
            "go",
            "package main\n"
            'import "fmt"\n'
            "func main() {\n"
            "    arr := []int{5, 3, 8, 4, 2}\n"
            "    n := len(arr)\n"
            "    for i := 0; i < n - 1; i++ {\n"
            "        for j := 0; j < n - i - 1; j++ {\n"
            "            if arr[j] > arr[j + 1] {\n"
            "                temp := arr[j]\n"
            "                arr[j] = arr[j + 1]\n"
            "                arr[j + 1] = temp\n"
            "            }\n"
            "        }\n"
            "    }\n"
            "    fmt.Println(arr)\n"
            "}\n",
            "[2, 3, 4, 5, 8]",
        ),
        (
            "rust",
            "fn main() {\n"
            "    let mut arr = vec![5, 3, 8, 4, 2];\n"
            "    let n = arr.len();\n"
            "    arr[0] = 1;\n"
            '    println!("{} {}", n, arr[0]);\n'
            "}\n",
            "5 1",
        ),
    ],
)
def test_multilang_arrays_and_indexing_across_languages(lang: str, code: str, expected_sub: str) -> None:
    res = simulate_code_execution(code, language=lang)
    assert res["status"] == "ok"
    assert res["errors_and_hints"] == []
    assert expected_sub in res["final_output"]


def test_out_of_bounds_array_access_emits_step_error() -> None:
    c_oob = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int arr[] = {1, 2, 3};\n"
        '    printf("%d\\n", arr[5]);\n'
        "    return 0;\n"
        "}\n"
    )
    c_res = simulate_code_execution(c_oob, language="c")
    assert any("Out of Bounds" in err["title"] for err in c_res["errors_and_hints"])
    assert any(s["process_type"] == "STEP_ERROR" for s in c_res["steps"])
    assert "<uninitialized:" not in c_res["final_output"]

    py_oob = "arr = [1, 2, 3]\narr[4] = 9\n"
    py_res = simulate_code_execution(py_oob, language="python")
    assert any("Out of Bounds" in err["title"] for err in py_res["errors_and_hints"])
    assert any(s["process_type"] == "STEP_ERROR" for s in py_res["steps"])


def test_headless_continuation_computes_final_output_past_step_cap() -> None:
    c_long_loop = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int total = 0;\n"
        "    for (int i = 1; i <= 100; i++) {\n"
        "        total += i;\n"
        "    }\n"
        '    printf("Sum = %d\\n", total);\n'
        "    return 0;\n"
        "}\n"
    )
    res = simulate_code_execution(c_long_loop, language="c")
    assert res["status"] == "ok"
    assert res["total_steps"] == MAX_SIMULATION_STEPS
    assert res["truncated"] is True
    assert res["incomplete_output"] is False
    assert res["final_output"] == "Sum = 5050\n"


def test_uninitialized_scalar_print_never_leaks_placeholder_in_stdout() -> None:
    c_uninit = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int x;\n"
        '    printf("%d\\n", x);\n'
        "    return 0;\n"
        "}\n"
    )
    res = simulate_code_execution(c_uninit, language="c")
    assert "<uninitialized:" not in res["final_output"]
    assert any(err["title"] == "Uninitialized Variable Read" for err in res["errors_and_hints"])
    assert any(s["process_type"] == "STEP_ERROR" for s in res["steps"])


def test_java_bubble_sort_post_loop_arrays_tostring_and_telemetry() -> None:
    java_bubble = (
        "import java.util.Arrays;\n"
        "\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {5, 3, 8, 4, 2};\n"
        "        int n = arr.length;\n"
        "        for (int i = 0; i < n - 1; i++) {\n"
        "            for (int j = 0; j < n - i - 1; j++) {\n"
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
    res = simulate_code_execution(java_bubble, language="java")
    assert res["status"] == "ok"
    assert res["errors_and_hints"] == []
    assert res["partial_trace"] is False
    assert res["final_output"].strip() == "Sorted array: [2, 3, 4, 5, 8]"

    steps = res["steps"]
    assert steps
    first_frame_lbl = steps[0]["call_frames"][0]["label"]
    assert "include <import" not in first_frame_lbl.lower()
    assert first_frame_lbl == "Import: java.util.Arrays"

    term_step = steps[-1]
    assert term_step["flow_phase"] == "TERMINATE"
    assert term_step["line_number"] == 17
    assert term_step["stdout_snapshot"] == res["final_output"]

    for step in steps:
        assert step["beginner_note"].strip()
        assert step["whats_happening"].strip()
        assert step["whats_not_happening"].strip()
        assert step["control_flow_role"].strip()
        assert step["timeline_tag"].strip()
        assert step["timeline_detail"].strip()
        assert step["call_frames"]


def test_java_bubble_sort_post_loop_print_loop_and_arrays_sort() -> None:
    java_loop_print = (
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {5, 3, 8, 4, 2};\n"
        "        int n = arr.length;\n"
        "        for (int i = 0; i < n - 1; i++) {\n"
        "            for (int j = 0; j < n - i - 1; j++) {\n"
        "                if (arr[j] > arr[j + 1]) {\n"
        "                    int temp = arr[j];\n"
        "                    arr[j] = arr[j + 1];\n"
        "                    arr[j + 1] = temp;\n"
        "                }\n"
        "            }\n"
        "        }\n"
        '        System.out.print("Sorted array: ");\n'
        "        for (int i = 0; i < n; i++) {\n"
        '            System.out.print(arr[i] + " ");\n'
        "        }\n"
        "    }\n"
        "}\n"
    )
    res_loop = simulate_code_execution(java_loop_print, language="java")
    assert res_loop["status"] == "ok"
    assert res_loop["errors_and_hints"] == []
    assert res_loop["final_output"].strip() == "Sorted array: 2 3 4 5 8"

    java_arrays_sort = (
        "import java.util.Arrays;\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {5, 3, 8, 4, 2};\n"
        "        Arrays.sort(arr);\n"
        "        System.out.println(Arrays.toString(arr));\n"
        "    }\n"
        "}\n"
    )
    res_builtin = simulate_code_execution(java_arrays_sort, language="java")
    assert res_builtin["status"] == "ok"
    assert res_builtin["errors_and_hints"] == []
    assert res_builtin["final_output"].strip() == "[2, 3, 4, 5, 8]"


@pytest.mark.parametrize(
    ("lang", "code", "expected_out", "expected_import_prefix"),
    [
        (
            "cpp",
            "#include <iostream>\n"
            "#include <algorithm>\n"
            "int main() {\n"
            "    int arr[] = {5, 3, 8, 4, 2};\n"
            "    std::sort(arr, arr + 5);\n"
            '    std::cout << arr << std::endl;\n'
            "    return 0;\n"
            "}\n",
            "[2, 3, 4, 5, 8]",
            "Include: <iostream>",
        ),
        (
            "javascript",
            "let arr = [5, 3, 8, 4, 2];\n"
            "arr.sort();\n"
            "console.log(arr);\n",
            "[2, 3, 4, 5, 8]",
            None,
        ),
        (
            "rust",
            "use std::io;\n"
            "fn main() {\n"
            "    let mut arr = vec![5, 3, 8, 4, 2];\n"
            "    arr[0] = 2;\n"
            '    println!("{:?}", arr);\n'
            "}\n",
            "[2, 3, 8, 4, 2]",
            "Use: std::io",
        ),
        (
            "go",
            "package main\n"
            'import "fmt"\n'
            "func main() {\n"
            "    arr := []int{5, 3, 8, 4, 2}\n"
            "    fmt.Println(arr)\n"
            "}\n",
            "[5, 3, 8, 4, 2]",
            "Package: main",
        ),
    ],
)
def test_multilang_array_output_and_import_labels(
    lang: str,
    code: str,
    expected_out: str,
    expected_import_prefix: str | None,
) -> None:
    res = simulate_code_execution(code, language=lang)
    assert res["status"] == "ok"
    assert res["errors_and_hints"] == []
    assert expected_out in res["final_output"]
    if expected_import_prefix is not None:
        assert res["steps"][0]["call_frames"][0]["label"] == expected_import_prefix


def test_unsupported_output_expression_sets_partial_trace_and_step_error() -> None:
    bad_java_out = (
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        System.out.println(mysteryHelper());\n"
        "    }\n"
        "}\n"
    )
    res = simulate_code_execution(bad_java_out, language="java")
    assert res["partial_trace"] is True
    assert len(res["errors_and_hints"]) >= 1
    err_steps = [s for s in res["steps"] if s["process_type"] == "STEP_ERROR"]
    assert err_steps
    for es in err_steps:
        assert "`" not in es["step_error"]["message"]
        assert "`" not in es["step_error"]["fix_hint"]


def test_java_multiline_bubble_sort_and_println() -> None:
    java_multiline = (
        "import java.util.Arrays;\n"
        "\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {5, 3, 8, 4, 2};\n"
        "        int n = arr.length;\n"
        "        for (int i = 0; i < n - 1; i++) {\n"
        "            for (int j = 0; j < n - i - 1; j++) {\n"
        "                if (arr[j] > arr[j + 1]) {\n"
        "                    int temp = arr[j];\n"
        "                    arr[j] = arr[j + 1];\n"
        "                    arr[j + 1] = temp;\n"
        "                }\n"
        "            }\n"
        "        }\n"
        '        System.out.println("Sorted array: "\n'
        "                + Arrays.toString(arr));\n"
        "    }\n"
        "}\n"
    )
    res = simulate_code_execution(java_multiline, language="java")
    assert res["status"] == "ok"
    assert res["partial_trace"] is False
    assert res["errors_and_hints"] == []
    assert res["final_output"].strip() == "Sorted array: [2, 3, 4, 5, 8]"

    term_step = res["steps"][-1]
    assert term_step["flow_phase"] == "TERMINATE"
    assert term_step["stdout_snapshot"] == res["final_output"]

    out_step = next(s for s in res["steps"] if s["process_type"] == "CONSOLE_OUTPUT")
    assert out_step["line_number"] == 16
    assert out_step["end_line"] == 17


def test_multiline_array_initializers_and_outputs_across_languages() -> None:
    java_ml_arr = (
        "import java.util.Arrays;\n"
        "public class Main {\n"
        "    public static void main(String[] args) {\n"
        "        int[] arr = {\n"
        "            5, 3,\n"
        "            8, 4, 2\n"
        "        };\n"
        "        Arrays.sort(arr);\n"
        "        System.out.println(Arrays.toString(arr));\n"
        "    }\n"
        "}\n"
    )
    j_res = simulate_code_execution(java_ml_arr, language="java")
    assert j_res["status"] == "ok"
    assert j_res["errors_and_hints"] == []
    assert j_res["final_output"].strip() == "[2, 3, 4, 5, 8]"
    arr_init = next(s for s in j_res["steps"] if "arr" in s.get("changed_variables", []))
    assert arr_init["line_number"] == 4
    assert arr_init["end_line"] == 7

    c_ml_printf = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int arr[] = {\n"
        "        5, 3,\n"
        "        8, 4, 2\n"
        "    };\n"
        "    printf(\n"
        '        "Sorted array: %d\\n",\n'
        "        arr[0]\n"
        "    );\n"
        "    return 0;\n"
        "}\n"
    )
    c_res = simulate_code_execution(c_ml_printf, language="c")
    assert c_res["status"] == "ok"
    assert c_res["errors_and_hints"] == []
    assert c_res["final_output"] == "Sorted array: 5\n"

    js_ml = (
        "let arr = [\n"
        "  5, 3,\n"
        "  8, 4, 2\n"
        "];\n"
        "arr.sort();\n"
        "console.log(\n"
        '  "Sorted array:",\n'
        "  arr\n"
        ");\n"
    )
    js_res = simulate_code_execution(js_ml, language="javascript")
    assert js_res["status"] == "ok"
    assert js_res["errors_and_hints"] == []
    assert js_res["final_output"] == "Sorted array: [2, 3, 4, 5, 8]\n"

    cpp_ml = (
        "#include <iostream>\n"
        "int main() {\n"
        "    int arr[] = {2, 3, 4, 5, 8};\n"
        '    std::cout << "Sorted: "\n'
        "              << arr[0] << std::endl;\n"
        "    return 0;\n"
        "}\n"
    )
    cpp_res = simulate_code_execution(cpp_ml, language="cpp")
    assert cpp_res["status"] == "ok"
    assert cpp_res["errors_and_hints"] == []
    assert cpp_res["final_output"] == "Sorted: 2\n"


@pytest.mark.parametrize(
    "swap_stmt",
    [
        "            [arr[j], arr[j + 1]] = [arr[j + 1], arr[j]];\n",
        "            [arr[j], arr[j + 1]] =\n            [arr[j + 1], arr[j]];\n",
    ],
)
def test_js_bubble_sort_destructuring_swap_and_script_end_label(swap_stmt: str) -> None:
    js_bubble = (
        "let arr = [5, 3, 8, 4, 2];\n"
        "let n = arr.length;\n"
        "for (let i = 0; i < n - 1; i++) {\n"
        "    for (let j = 0; j < n - i - 1; j++) {\n"
        "        if (arr[j] > arr[j + 1]) {\n"
        f"{swap_stmt}"
        "        }\n"
        "    }\n"
        "}\n"
        'console.log("Sorted array:", arr);\n'
    )
    res = simulate_code_execution(js_bubble, language="javascript")
    assert res["status"] == "ok"
    assert res["partial_trace"] is False
    assert res["errors_and_hints"] == []
    assert res["final_output"].strip() == "Sorted array: [2, 3, 4, 5, 8]"

    swap_steps = [s for s in res["steps"] if "Swapped `arr[" in s["beginner_note"]]
    assert swap_steps
    assert "-> `arr` is now `[3, 5, 8, 4, 2]`." in swap_steps[0]["beginner_note"]

    term_step = res["steps"][-1]
    assert term_step["flow_phase"] == "TERMINATE"
    assert term_step["call_frames"][0]["label"] == "<script> finished"
    assert term_step["stdout_snapshot"] == res["final_output"]


def test_go_parallel_swap_and_unsupported_assignment_guard() -> None:
    go_code = (
        "package main\n"
        'import "fmt"\n'
        "func main() {\n"
        "    arr := []int{5, 3, 8}\n"
        "    arr[0], arr[1] = arr[1], arr[0]\n"
        "    fmt.Println(arr)\n"
        "}\n"
    )
    go_res = simulate_code_execution(go_code, language="go")
    assert go_res["status"] == "ok"
    assert go_res["errors_and_hints"] == []
    assert go_res["final_output"].strip() == "[3, 5, 8]"

    js_bad_assign = (
        "let x = 1;\n"
        "unknownObj.nestedProp = 42;\n"
    )
    bad_res = simulate_code_execution(js_bad_assign, language="javascript")
    assert bad_res["partial_trace"] is True
    assert any(err["title"] == "Unsupported assignment expression" for err in bad_res["errors_and_hints"])
    for err in bad_res["errors_and_hints"]:
        assert "`" not in err["message"]
        assert "`" not in err["fix_hint"]
