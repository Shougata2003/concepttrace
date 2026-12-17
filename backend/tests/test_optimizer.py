from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.analyzers.code_optimizer import analyze_topic_complexity_and_optimization
from app.engine.execution_simulator import simulate_code_execution
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    db_path = tmp_path / "test_optimizer.db"
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(db_path))
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("code", "lang", "expected_topic"),
    [
        (
            "class Node:\n    def __init__(self, data):\n        self.data = data\n        self.next = None\ndef trav(head):\n    t = head\n    while t.next is not None:\n        t = t.next\n",
            "python",
            "Linked List",
        ),
        (
            "def climb(n):\n    dp = [0] * (n + 1)\n    dp[0] = 1\n    dp[1] = 1\n    for i in range(2, n + 1):\n        dp[i] = dp[i - 1] + dp[i - 2]\n    return dp[n]\n",
            "python",
            "Dynamic Programming",
        ),
        (
            "from collections import deque\nq = deque()\nq.append(1)\nx = q.popleft()\n",
            "python",
            "Queue",
        ),
        (
            "stack = []\nstack.append(10)\ntop = stack.pop()\n",
            "python",
            "Stack",
        ),
        (
            "def dfs(graph, node, visited):\n    visited.add(node)\n    for nxt in graph[node]:\n        if nxt not in visited:\n            dfs(graph, nxt, visited)\n",
            "python",
            "Graph",
        ),
        (
            "class TreeNode:\n    pass\ndef inorder(root):\n    if root is None:\n        return\n    inorder(root.left)\n    inorder(root.right)\n",
            "python",
            "Tree",
        ),
        (
            "def binary_search(nums, target):\n    low, high = 0, len(nums) - 1\n    while low <= high:\n        mid = (low + high) // 2\n        if nums[mid] == target:\n            return mid\n        elif nums[mid] < target:\n            low = mid + 1\n        else:\n            high = mid - 1\n    return -1\n",
            "python",
            "Binary Search",
        ),
        (
            "def fact(n):\n    if n <= 1:\n        return 1\n    return n * fact(n - 1)\n",
            "python",
            "Recursion",
        ),
        (
            "class Employee {\n    void calc() {}\n}\nclass PermanentEmployee extends Employee {\n    @Override\n    void calc() {}\n}\n",
            "java",
            "OOP / Polymorphism",
        ),
    ],
)
def test_topic_detection_across_dsa_patterns(code: str, lang: str, expected_topic: str) -> None:
    res = analyze_topic_complexity_and_optimization(code, language=lang)
    assert res["detected_topic"] == expected_topic
    assert res["topic_confidence"] > 0.7


def test_complexity_estimates_nested_loops_and_binary_search() -> None:
    nested = (
        "def has_dup(arr):\n"
        "    for i in range(len(arr)):\n"
        "        for j in range(i + 1, len(arr)):\n"
        "            if arr[i] == arr[j]:\n"
        "                return True\n"
        "    return False\n"
    )
    nested_res = analyze_topic_complexity_and_optimization(nested, language="python")
    assert nested_res["original_complexity"]["time"] == "O(n^2)"

    bsearch = (
        "def search(arr, x):\n"
        "    low, high = 0, len(arr) - 1\n"
        "    while low <= high:\n"
        "        mid = (low + high) // 2\n"
        "        if arr[mid] == x:\n"
        "            return mid\n"
        "        low = mid + 1\n"
        "    return -1\n"
    )
    bsearch_res = analyze_topic_complexity_and_optimization(bsearch, language="python")
    assert bsearch_res["detected_topic"] == "Binary Search"
    assert bsearch_res["original_complexity"]["time"] == "O(log n)"


def test_naive_fib_recursion_detects_exponential_and_verifies_dp_optimization() -> None:
    fib_code = (
        "def fib(n):\n"
        "    if n <= 1:\n"
        "        return n\n"
        "    return fib(n - 1) + fib(n - 2)\n"
        "print(fib(6))\n"
    )
    res = analyze_topic_complexity_and_optimization(fib_code, language="python")
    assert res["original_complexity"]["time"] == "O(2^n)"
    opt = res["optimized_suggestion"]
    assert opt["available"] is True
    assert opt["time"] == "O(n)"
    assert opt["space"] == "O(1)"
    assert opt["output_verified"] is True
    assert "for _ in range(2" in opt["optimized_code"]


def test_dp_simulation_emits_dp_state_transition_role() -> None:
    dp_code = (
        "dp = [0, 1, 0, 0]\n"
        "for i in range(2, 4):\n"
        "    dp[i] = dp[i - 1] + dp[i - 2]\n"
        "print(dp[3])\n"
    )
    sim = simulate_code_execution(dp_code, language="python")
    assert sim["status"] == "ok"
    assert sim["final_output"] == "2\n"
    assert sim["code_structure_report"]["detected_topic"] == "Dynamic Programming"
    roles = {s.get("control_flow_role") for s in sim["steps"]}
    assert "DP STATE TRANSITION" in roles
    assert "LOOP ITERATION" in roles
    assert "PROGRAM END" in roles


def test_evidence_report_consistency_and_optimize_endpoint(client: TestClient) -> None:
    code = (
        "def sum_items(nums):\n"
        "    total = 0\n"
        "    for x in nums:\n"
        "        total += x\n"
        "    return total\n"
        "print(sum_items([1, 2, 3]))\n"
    )
    opt_resp = client.post("/api/optimize", json={"source_code": code, "language": "python"})
    assert opt_resp.status_code == 200
    assert opt_resp.json()["original_complexity"]["time"] == "O(n)"

    sub_resp = client.post(
        "/api/submissions",
        json={"student_ref": "student_report_check", "language": "python", "source_code": code},
    )
    assert sub_resp.status_code == 201
    assert sub_resp.json()["complexity_and_optimization"]["original_complexity"]["time"] == "O(n)"
    sub_id = sub_resp.json()["id"]

    analyze_resp = client.post(f"/api/submissions/{sub_id}/analyze")
    assert analyze_resp.status_code == 200
    assessment_id = analyze_resp.json()["assessment_id"]

    # Start Q1 (selects loops by highest P(c)) and answer it; next queued concept gets PENDING_PROBE.
    q1 = client.post(f"/api/assessments/{assessment_id}/start").json()
    ans1 = client.post(
        f"/api/assessments/{assessment_id}/answer",
        json={"event_id": q1["event_id"], "answer": "The loop checks each item in nums until exhausted; without updating or exhausting it runs forever."},
    )
    assert ans1.status_code == 200

    report = client.get(f"/api/reports/{assessment_id}").json()
    outcomes_by_concept = {o["concept"]: o for o in report["concept_outcomes"]}
    for outcome in outcomes_by_concept.values():
        if outcome["answered_probes"] == 0:
            assert outcome["status"] != "UNTESTED" or outcome["question_count"] == 0
            if outcome["pending_probes"] > 0:
                assert outcome["status"] == "PENDING_PROBE"
                assert outcome["question_count"] == 0

    for ev in report["events"]:
        assert ev["educator_review_status"] is None

    spans = [n for n in report["evidence_graph"]["nodes"] if n["node_type"] == "CODE_SPAN"]
    assert spans
    for sp in spans:
        assert isinstance(sp["snippet"], str) and sp["snippet"].strip()
