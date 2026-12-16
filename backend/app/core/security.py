import ast
from typing import Final

MAX_SOURCE_BYTES: Final[int] = 16_384
MAX_SOURCE_LINES: Final[int] = 300
MAX_AST_NODES: Final[int] = 1_500
MAX_AST_DEPTH: Final[int] = 40


class SubmissionValidationError(ValueError):
    """Raised when submitted Python source violates static safety limits."""


def validate_source_submission(source_code: str) -> list[str]:
    """Validate raw source text against emptiness, byte-size, and line-count limits."""
    if not isinstance(source_code, str):
        raise SubmissionValidationError("Source code must be a string.")

    if not source_code.strip():
        raise SubmissionValidationError("Source code cannot be empty or whitespace-only.")

    if "\x00" in source_code:
        raise SubmissionValidationError("Source code cannot contain null bytes.")

    byte_size = len(source_code.encode("utf-8"))
    if byte_size > MAX_SOURCE_BYTES:
        raise SubmissionValidationError(
            f"Source code exceeds maximum size of {MAX_SOURCE_BYTES} bytes (got {byte_size})."
        )

    lines = source_code.splitlines()
    if len(lines) > MAX_SOURCE_LINES:
        raise SubmissionValidationError(
            f"Source code exceeds maximum line count of {MAX_SOURCE_LINES} lines (got {len(lines)})."
        )

    return lines


def safe_ast_parse(source_code: str) -> ast.Module:
    """Parse Python source statically, converting parser resource errors to SubmissionValidationError."""
    try:
        return ast.parse(source_code)
    except (RecursionError, MemoryError, ValueError) as exc:
        raise SubmissionValidationError(
            "Source code violates static AST parser safety limits."
        ) from exc


def safe_ast_unparse(tree: ast.AST) -> str:
    """Fix locations and unparse an AST safely, converting resource errors to SubmissionValidationError."""
    try:
        ast.fix_missing_locations(tree)
        return ast.unparse(tree)
    except (RecursionError, MemoryError, ValueError) as exc:
        raise SubmissionValidationError(
            "AST unparsing violated static safety limits."
        ) from exc


def validate_ast_limits(tree: ast.AST) -> tuple[int, int]:
    """Iteratively verify AST node count and nesting depth without recursion."""
    node_count = 0
    max_depth = 0
    stack: list[tuple[ast.AST, int]] = [(tree, 1)]

    while stack:
        node, depth = stack.pop()
        node_count += 1
        if depth > max_depth:
            max_depth = depth

        if depth > MAX_AST_DEPTH:
            raise SubmissionValidationError(
                f"AST nesting depth exceeds maximum limit of {MAX_AST_DEPTH} levels."
            )

        if node_count > MAX_AST_NODES:
            raise SubmissionValidationError(
                f"AST node count exceeds maximum limit of {MAX_AST_NODES} nodes."
            )

        for child in ast.iter_child_nodes(node):
            stack.append((child, depth + 1))

    return node_count, max_depth
