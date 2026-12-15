import ast

import pytest

from app.analyzers.python_parser import analyze_python_code
from app.core.security import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    MAX_SOURCE_BYTES,
    MAX_SOURCE_LINES,
    SubmissionValidationError,
    validate_ast_limits,
    validate_source_submission,
)


def test_analyze_valid_code() -> None:
    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    result = analyze_python_code(code)

    assert result["status"] == "ok"
    assert result["line"] is None
    assert isinstance(result["tree"], ast.Module)
    assert result["lines"] == ["def add(a: int, b: int) -> int:", "    return a + b"]


@pytest.mark.parametrize("empty_input", ["", "   ", "\n\t\n"])
def test_analyze_empty_or_whitespace_input(empty_input: str) -> None:
    result = analyze_python_code(empty_input)

    assert result["status"] == "validation_error"
    assert result["tree"] is None
    assert result["line"] is None
    assert "empty" in result["message"].lower()


def test_analyze_syntax_error() -> None:
    code = "def broken(:\n    pass\n"
    result = analyze_python_code(code)

    assert result["status"] == "syntax_error"
    assert result["tree"] is None
    assert result["line"] == 1
    assert result["message"]


def test_analyze_ast_depth_limit() -> None:
    # Build > MAX_AST_DEPTH nested `if True:` blocks to exceed the AST depth cap.
    depth = MAX_AST_DEPTH + 5
    lines = ["    " * i + "if True:" for i in range(depth)]
    lines.append("    " * depth + "x = 1")
    deep_code = "\n".join(lines)

    result = analyze_python_code(deep_code)

    assert result["status"] == "validation_error"
    assert result["tree"] is None
    assert "depth" in result["message"].lower()


def test_analyze_ast_node_count_limit() -> None:
    # A single long list literal creates > MAX_AST_NODES Constant nodes within byte/line limits.
    items = ", ".join(["1"] * (MAX_AST_NODES + 50))
    code = f"nums = [{items}]"

    result = analyze_python_code(code)

    assert result["status"] == "validation_error"
    assert result["tree"] is None
    assert "node count" in result["message"].lower()


def test_validate_source_size_and_line_limits() -> None:
    oversized = "x = 1\n" * (MAX_SOURCE_LINES + 1)
    with pytest.raises(SubmissionValidationError, match="line count"):
        validate_source_submission(oversized)

    too_many_bytes = "a = '" + ("x" * MAX_SOURCE_BYTES) + "'"
    with pytest.raises(SubmissionValidationError, match="bytes"):
        validate_source_submission(too_many_bytes)


def test_validate_ast_limits_accepts_simple_tree() -> None:
    tree = ast.parse("x = 1\ny = x + 2\n")
    node_count, max_depth = validate_ast_limits(tree)
    assert node_count > 0
    assert 1 <= max_depth <= MAX_AST_DEPTH
