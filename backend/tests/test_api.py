from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

SAMPLE_LINKED_LIST_PATH = (
    Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    db_path = tmp_path / "test_concepttrace.db"
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(db_path))
    with TestClient(app) as test_client:
        yield test_client


def _sample_code() -> str:
    return SAMPLE_LINKED_LIST_PATH.read_text(encoding="utf-8")


def test_health_and_submission_validation_and_404s(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    # Empty code rejected with 400/422.
    empty_resp = client.post(
        "/api/submissions",
        json={"student_ref": "stu_0", "language": "python", "source_code": "   "},
    )
    assert empty_resp.status_code in (400, 422)

    # SyntaxError rejected with 400/422.
    syntax_resp = client.post(
        "/api/submissions",
        json={"student_ref": "stu_0", "language": "python", "source_code": "def bad(:\n    pass"},
    )
    assert syntax_resp.status_code in (400, 422)

    # Valid submission created and retrievable.
    create_resp = client.post(
        "/api/submissions",
        json={"student_ref": "stu_1", "language": "python", "source_code": _sample_code()},
    )
    assert create_resp.status_code == 201
    sub_id = create_resp.json()["id"]

    get_resp = client.get(f"/api/submissions/{sub_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["student_ref"] == "stu_1"

    # Unknown API route must return 404 even when SPA fallback is mounted.
    assert client.get("/api/nonexistent").status_code == 404
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "text/html" in root_resp.headers["content-type"]

    # Unknown IDs return 404.
    assert client.get("/api/submissions/99999").status_code == 404
    assert client.post("/api/submissions/99999/analyze").status_code == 404
    assert client.post("/api/assessments/99999/start").status_code == 404
    assert client.get("/api/reports/99999").status_code == 404
    assert (
        client.patch(
            "/api/events/99999/review",
            json={"educator_review_status": "CONFIRMED"},
        ).status_code
        == 404
    )


def test_end_to_end_flow_student_a_demonstrated(client: TestClient) -> None:
    sub_resp = client.post(
        "/api/submissions",
        json={"student_ref": "student_a", "language": "python", "source_code": _sample_code()},
    )
    assert sub_resp.status_code == 201
    sub_id = sub_resp.json()["id"]

    analyze_resp = client.post(f"/api/submissions/{sub_id}/analyze")
    assert analyze_resp.status_code == 200
    analyze_data = analyze_resp.json()
    assessment_id = analyze_data["assessment_id"]
    assert "linked_list_traversal" in analyze_data["detected_concepts"]
    assert len(analyze_data["evidence"]) >= 3

    start_resp = client.post(f"/api/assessments/{assessment_id}/start")
    assert start_resp.status_code == 200
    q1 = start_resp.json()
    assert q1["question_number"] == 1
    assert q1["concept"] == "linked_list_traversal"
    assert q1["mutated_code"] is not None
    assert "while temp is not None:" in q1["mutated_code"]
    assert q1["visual_trace"] == {"type": "LINKED_LIST", "nodes": ["10", "20", "None"]}

    answer_resp = client.post(
        f"/api/assessments/{assessment_id}/answer",
        json={
            "event_id": q1["event_id"],
            "answer": (
                "It prints the final node data 20 too, exits with temp == None "
                "instead of the tail node, and an empty list head = None runs safely "
                "without an AttributeError."
            ),
        },
    )
    assert answer_resp.status_code == 200
    ans_data = answer_resp.json()
    assert ans_data["evaluation_status"] == "demonstrated"
    assert ans_data["updated_uncertainty"] == 0.10
    assert ans_data["human_review_required"] is False
    assert ans_data["next_question"] is not None
    assert ans_data["next_question"]["concept"] != "linked_list_traversal"

    report_resp = client.get(f"/api/reports/{assessment_id}")
    assert report_resp.status_code == 200
    report = report_resp.json()
    assert report["assessment_id"] == assessment_id
    assert report["evidence_graph"]["traceability_complete"] is True


def test_end_to_end_flow_student_b_incomplete_triggers_followup_and_review(
    client: TestClient,
) -> None:
    sub_id = client.post(
        "/api/submissions",
        json={"student_ref": "student_b", "language": "python", "source_code": _sample_code()},
    ).json()["id"]
    assessment_id = client.post(f"/api/submissions/{sub_id}/analyze").json()["assessment_id"]
    q1 = client.post(f"/api/assessments/{assessment_id}/start").json()

    # Partial answer on Q1 triggers FOLLOWUP_TRACE on linked_list_traversal.
    ans1 = client.post(
        f"/api/assessments/{assessment_id}/answer",
        json={
            "event_id": q1["event_id"],
            "answer": "It moves through the list and prints the last node",
        },
    ).json()
    assert ans1["evaluation_status"] == "partially_demonstrated"
    assert ans1["updated_uncertainty"] == 0.50
    assert ans1["assessment_completed"] is False
    assert ans1["next_question"] is not None
    q2 = ans1["next_question"]
    assert q2["question_number"] == 2
    assert q2["concept"] == "linked_list_traversal"
    assert q2["probe_mode"] == "FOLLOWUP_TRACE"
    assert "[10] -> [20] -> None" in q2["question"]

    # Terse answer on Q2 triggers insufficient_evidence.
    ans2 = client.post(
        f"/api/assessments/{assessment_id}/answer",
        json={"event_id": q2["event_id"], "answer": "prints 10 20"},
    ).json()
    assert ans2["evaluation_status"] == "insufficient_evidence"

    # Educator review override on Q1 event.
    review_resp = client.patch(
        f"/api/events/{q1['event_id']}/review",
        json={"educator_review_status": "OVERRIDDEN"},
    )
    assert review_resp.status_code == 200
    assert review_resp.json() == {
        "event_id": q1["event_id"],
        "educator_review_status": "OVERRIDDEN",
    }

    report = client.get(f"/api/reports/{assessment_id}").json()
    assert report["evidence_graph"]["traceability_complete"] is True
    q1_events = [ev for ev in report["events"] if ev["event_id"] == q1["event_id"]]
    assert len(q1_events) == 1
    assert q1_events[0]["educator_review_status"] == "OVERRIDDEN"


def test_benchmark_endpoint_returns_paired_method_comparison(client: TestClient) -> None:
    resp = client.get("/api/benchmark")
    assert resp.status_code == 200
    data = resp.json()

    assert "deterministic benchmark comparison" in data["methodology_note"].lower()
    assert data["metrics"]["hidden_gap_detection"]["method_a_rate"] == 0.0
    assert data["metrics"]["hidden_gap_detection"]["method_b_rate"] == 1.0
    assert data["metrics"]["evidence_traceability"]["method_b_rate"] == 1.0

    assert len(data["cases"]) == 2
    student_a, student_b = data["cases"]
    assert "Student A" in student_a["student_profile"]
    assert student_a["method_b"]["final_evaluation_status"] == "demonstrated"

    assert "Student B" in student_b["student_profile"]
    assert student_b["method_a"]["verdict"] == "PASS"
    assert student_b["method_b"]["hidden_gap_detected"] is True
