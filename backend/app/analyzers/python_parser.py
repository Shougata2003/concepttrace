from typing import Any

from app.core.security import (
    SubmissionValidationError,
    safe_ast_parse,
    validate_ast_limits,
    validate_source_submission,
)


def _error_result(
    status: str,
    message: str,
    lines: list[str],
    line: int | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "line": line,
        "tree": None,
        "lines": lines,
    }


def analyze_python_code(source_code: str) -> dict[str, Any]:
    """Statically validate and parse Python source code without executing it."""
    lines = source_code.splitlines() if isinstance(source_code, str) else []

    try:
        lines = validate_source_submission(source_code)
        tree = safe_ast_parse(source_code)
        validate_ast_limits(tree)
    except SubmissionValidationError as exc:
        return _error_result(status="validation_error", message=str(exc), lines=lines)
    except SyntaxError as exc:
        return _error_result(
            status="syntax_error",
            message=exc.msg or str(exc),
            lines=lines,
            line=exc.lineno,
        )
    except (RecursionError, MemoryError, ValueError) as exc:
        return _error_result(
            status="validation_error",
            message="Source code nesting or structure exceeds parser safety limits.",
            lines=lines,
        )

    return {
        "status": "ok",
        "message": "Code parsed successfully.",
        "line": None,
        "tree": tree,
        "lines": lines,
    }
