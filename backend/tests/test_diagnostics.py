"""Tests for Milestone 12 comprehensive diagnostics and API integration."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.analyzers.comprehensive_diagnostics import run_comprehensive_diagnostics
from app.main import app

SAMPLE_PATH = Path(__file__).resolve().parents[2] / "sample_data" / "linked_list_example.py"


def test_diagnostics_reports_syntax_error_with_exact_line() -> None:
    bad_code = (
        "def greet(name):\n"
        "    if name == 'Ada'\n"
        "        return 'hi'\n"
    )
    report = run_comprehensive_diagnostics(bad_code, "python")

    assert report["is_valid"] is False
    assert report["status_label"] == "Issues Found in Code"
    syntax_issues = [item for item in report["whats_wrong"] if item["category"] == "Syntax Error"]
    assert syntax_issues
    assert syntax_issues[0]["line"] == 2
    assert syntax_issues[0]["fix_hint"]


def test_diagnostics_flags_unreachable_code_after_return() -> None:
    code = (
        "def compute(x):\n"
        "    return x + 1\n"
        "    y = x * 2\n"
        "    print(y)\n"
    )
    report = run_comprehensive_diagnostics(code, "python")

    assert report["is_valid"] is False
    categories = {item["category"] for item in report["whats_wrong"]}
    assert "Unreachable Code" in categories


def test_diagnostics_flags_infinite_loop_and_uninitialized_variable() -> None:
    infinite_code = (
        "def spin():\n"
        "    while True:\n"
        "        count = 1\n"
        "        print(unknown_var)\n"
    )
    report = run_comprehensive_diagnostics(infinite_code, "python")

    assert report["is_valid"] is False
    categories = {item["category"] for item in report["whats_wrong"]}
    assert "Infinite Loop Risk" in categories
    assert "Uninitialized Variable" in categories


def test_diagnostics_flags_linked_list_loop_without_pointer_advance() -> None:
    stuck_ll = (
        "class Node:\n"
        "    def __init__(self, data):\n"
        "        self.data = data\n"
        "        self.next = None\n\n"
        "def traverse(head):\n"
        "    temp = head\n"
        "    while temp is not None:\n"
        "        print(temp.data)\n"
    )
    report = run_comprehensive_diagnostics(stuck_ll, "python")

    assert report["is_valid"] is False
    categories = {item["category"] for item in report["whats_wrong"]}
    assert "Infinite Loop Risk" in categories


def test_diagnostics_flags_unsafe_chained_next_dereference() -> None:
    unsafe_code = (
        "class Node:\n"
        "    def __init__(self, data):\n"
        "        self.data = data\n"
        "        self.next = None\n\n"
        "def peek_next(temp):\n"
        "    if temp is not None:\n"
        "        print(temp.next.data)\n"
    )
    report = run_comprehensive_diagnostics(unsafe_code, "python")

    assert report["is_valid"] is False
    categories = {item["category"] for item in report["whats_wrong"]}
    assert "Null Pointer Risk" in categories


def test_diagnostics_passes_clean_python_sample() -> None:
    sample_code = SAMPLE_PATH.read_text(encoding="utf-8")
    report = run_comprehensive_diagnostics(sample_code, "python")

    assert report["is_valid"] is True
    assert report["status_label"] == "Code Passed All Checks"
    assert report["whats_wrong"] == []
    assert len(report["whats_right"]) >= 1
    assert report["structure_summary"]["plain_english_summary"]
    assert len(report["structure_summary"]["functions"]) >= 1


def test_diagnostics_passes_clean_multilanguage_inputs() -> None:
    snippets = {
        "c": (
            "#include <stdio.h>\n"
            "int sum_to_n(int n) {\n"
            "    int total = 0;\n"
            "    for (int i = 1; i <= n; i++) {\n"
            "        total += i;\n"
            "    }\n"
            "    return total;\n"
            "}\n"
        ),
        "java": (
            "public class Main {\n"
            "    public static int doubleVal(int x) {\n"
            "        return x * 2;\n"
            "    }\n"
            "}\n"
        ),
        "javascript": (
            "function greet(items) {\n"
            "    for (let i = 0; i < items.length; i++) {\n"
            "        console.log(items[i]);\n"
            "    }\n"
            "}\n"
        ),
        "go": (
            "package main\n"
            "import \"fmt\"\n"
            "func main() {\n"
            "    x := 10\n"
            "    fmt.Println(x)\n"
            "}\n"
        ),
    }

    for lang, code in snippets.items():
        report = run_comprehensive_diagnostics(code, lang)
        assert report["language"] == lang
        assert report["is_valid"] is True, f"{lang} failed: {report['whats_wrong']}"
        assert report["status_label"] == "Code Passed All Checks"
        assert len(report["whats_right"]) >= 1


def test_diagnostics_endpoints_integration(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(tmp_path / "test_diag.db"))
    sample_code = SAMPLE_PATH.read_text(encoding="utf-8")

    with TestClient(app) as client:
        diag_res = client.post(
            "/api/diagnostics",
            json={"source_code": sample_code, "language": "python"},
        )
        assert diag_res.status_code == 200
        diag_data = diag_res.json()
        assert diag_data["is_valid"] is True
        assert diag_data["status_label"] == "Code Passed All Checks"

        sub_res = client.post(
            "/api/submissions",
            json={
                "student_ref": "diag-tester",
                "language": "python",
                "source_code": sample_code,
            },
        )
        assert sub_res.status_code == 201
        assert sub_res.json()["diagnostics"]["is_valid"] is True

        sim_res = client.post(
            "/api/simulate",
            json={"source_code": sample_code, "language": "python"},
        )
        assert sim_res.status_code == 200
        assert sim_res.json()["diagnostics"]["is_valid"] is True


def test_structure_summary_has_no_raw_markdown_markers() -> None:
    c_code = (
        "#include<stdio.h>\n"
        "int main(){\n"
        '    printf("Hello World");\n'
        "    return 0;\n"
        "}\n"
    )
    report = run_comprehensive_diagnostics(c_code, "c")
    assert report["is_valid"] is True
    summary_text = report["structure_summary"]["plain_english_summary"]
    assert "**" not in summary_text
    assert "Functions & Expressions" in summary_text


def test_diagnostics_flags_scanf_missing_ampersand_and_format_mismatch() -> None:
    bad_c = (
        "#include <stdio.h>\n"
        "int main() {\n"
        "    int a, b;\n"
        '    scanf("%d %d", &a, b);\n'
        '    printf("Sum = %d %d\\n", a);\n'
        "    return 0;\n"
        "}\n"
    )
    report = run_comprehensive_diagnostics(bad_c, "c")
    assert report["is_valid"] is False
    categories = {item["category"] for item in report["whats_wrong"]}
    assert "Input Pointer Risk" in categories
    assert "Format Specifier Mismatch" in categories
    for item in report["whats_wrong"]:
        assert item["fix_hint"]


