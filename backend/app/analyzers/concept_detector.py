import ast
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from app.analyzers.python_parser import analyze_python_code

CONCEPTS_PATH: Final[Path] = Path(__file__).resolve().parent.parent / "data" / "concepts.json"
NEXT_ATTRIBUTE_NAMES: Final[frozenset[str]] = frozenset({"next", "next_node", "nxt"})


@lru_cache(maxsize=1)
def _load_enabled_concept_ids() -> tuple[str, ...]:
    """Load enabled concept IDs in taxonomy order from concepts.json."""
    raw = json.loads(CONCEPTS_PATH.read_text(encoding="utf-8"))
    return tuple(item["id"] for item in raw if item.get("enabled") is True)


def _extract_snippet(lines: list[str], start_line: int, end_line: int) -> str:
    """Slice 1-indexed inclusive source lines into a snippet string."""
    return "\n".join(lines[start_line - 1 : end_line])


def _is_none_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _unwrap_not_none_expr(test: ast.expr) -> ast.expr | None:
    """Return the tested expression for `<expr> is not None`, `<expr> != None`, or `<expr>`."""
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        op = test.ops[0]
        if isinstance(op, (ast.IsNot, ast.NotEq)):
            left, right = test.left, test.comparators[0]
            if _is_none_constant(right):
                return left
            if _is_none_constant(left):
                return right
        return None
    return test


def _iter_loop_statements(body: list[ast.stmt]) -> list[ast.stmt]:
    """Collect statements inside a loop body without entering nested defs/classes."""
    collected: list[ast.stmt] = []
    stack: list[ast.stmt] = list(reversed(body))
    while stack:
        stmt = stack.pop()
        collected.append(stmt)
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for child in ast.iter_child_nodes(stmt):
            if isinstance(child, ast.stmt):
                stack.append(child)
    return collected


def _find_advancing_attribute(
    body: list[ast.stmt],
    pointer_var: str,
    expected_attr: str | None = None,
) -> str | None:
    """Return the attribute name if `pointer_var = pointer_var.<attr>` appears in body."""
    for stmt in _iter_loop_statements(body):
        targets: list[ast.expr] = []
        value: ast.expr | None = None

        if isinstance(stmt, ast.Assign):
            targets = stmt.targets
            value = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets = [stmt.target]
            value = stmt.value

        if value is None or not isinstance(value, ast.Attribute):
            continue
        if not isinstance(value.value, ast.Name) or value.value.id != pointer_var:
            continue
        if expected_attr is not None and value.attr != expected_attr:
            continue
        if any(isinstance(target, ast.Name) and target.id == pointer_var for target in targets):
            return value.attr

    return None


def _match_linked_list_traversal(
    node: ast.While,
    lines: list[str],
) -> dict[str, Any] | None:
    """Match semantic pointer traversal conditions on an `ast.While` node."""
    target_expr = _unwrap_not_none_expr(node.test)
    if target_expr is None:
        return None

    pointer_var: str | None = None
    next_attr: str | None = None
    advances_pointer = False

    if isinstance(target_expr, ast.Attribute) and isinstance(target_expr.value, ast.Name):
        pointer_var = target_expr.value.id
        next_attr = target_expr.attr
        advances_pointer = _find_advancing_attribute(node.body, pointer_var, next_attr) is not None
        if next_attr not in NEXT_ATTRIBUTE_NAMES and not advances_pointer:
            return None
    elif isinstance(target_expr, ast.Name):
        pointer_var = target_expr.id
        matched_attr = _find_advancing_attribute(node.body, pointer_var)
        if matched_attr is None or matched_attr not in NEXT_ATTRIBUTE_NAMES:
            return None
        next_attr = matched_attr
        advances_pointer = True
    else:
        return None

    start_line = node.lineno
    end_line = node.end_lineno or node.lineno
    return {
        "pointer_variable": pointer_var,
        "next_attribute": next_attr,
        "advances_pointer": advances_pointer,
        "start_line": start_line,
        "end_line": end_line,
        "snippet": _extract_snippet(lines, start_line, end_line),
        "confidence": 0.95 if advances_pointer else 0.7,
    }


def extract_code_evidence(source_code: str, language: str = "python") -> dict[str, Any]:
    """Extract AST/CST-backed evidence for enabled concepts in Python or supported Tree-sitter languages."""
    lang = language.strip().lower()
    if lang != "python":
        from app.analyzers.multilang_analyzer import extract_multilang_evidence

        return extract_multilang_evidence(source_code, language=lang)

    analysis = analyze_python_code(source_code)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        return {
            "status": analysis["status"],
            "message": analysis["message"],
            "line": analysis["line"],
            "concepts": [],
            "evidence": {},
        }

    tree: ast.Module = analysis["tree"]
    lines: list[str] = analysis["lines"]
    enabled_ids = _load_enabled_concept_ids()

    raw_evidence: dict[str, list[dict[str, Any]]] = {cid: [] for cid in enabled_ids}

    def _visit_py(node: ast.AST, enclosing_class: str | None = None) -> None:
        next_class = node.name if isinstance(node, ast.ClassDef) else enclosing_class
        if "functions" in raw_evidence and isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            start_line = node.lineno
            end_line = node.end_lineno or node.lineno
            has_value_return = False
            has_any_return = False
            has_loop = False
            sub_stack: list[ast.AST] = list(node.body)
            while sub_stack:
                sub = sub_stack.pop()
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(sub, ast.Return):
                    has_any_return = True
                    if sub.value is not None:
                        has_value_return = True
                elif isinstance(sub, (ast.For, ast.AsyncFor, ast.While)):
                    has_loop = True
                sub_stack.extend(ast.iter_child_nodes(sub))
            ann_void = (
                isinstance(node.returns, ast.Constant) and node.returns.value is None
            )
            qualified_name = f"{enclosing_class}.{node.name}" if enclosing_class else node.name
            raw_evidence["functions"].append(
                {
                    "name": node.name,
                    "qualified_name": qualified_name,
                    "class_name": enclosing_class,
                    "has_return": has_any_return,
                    "has_value_return": has_value_return,
                    "has_loop": has_loop,
                    "is_void": ann_void or not has_value_return,
                    "is_override": False,
                    "is_async": isinstance(node, ast.AsyncFunctionDef),
                    "start_line": start_line,
                    "end_line": end_line,
                    "snippet": _extract_snippet(lines, start_line, end_line),
                    "confidence": 1.0,
                }
            )
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            start_line = node.lineno
            end_line = node.end_lineno or node.lineno
            loop_type = (
                "for"
                if isinstance(node, ast.For)
                else "async_for"
                if isinstance(node, ast.AsyncFor)
                else "while"
            )
            if "loops" in raw_evidence:
                raw_evidence["loops"].append(
                    {
                        "loop_type": loop_type,
                        "start_line": start_line,
                        "end_line": end_line,
                        "snippet": _extract_snippet(lines, start_line, end_line),
                        "confidence": 1.0,
                    }
                )
            if "linked_list_traversal" in raw_evidence and isinstance(node, ast.While):
                traversal = _match_linked_list_traversal(node, lines)
                if traversal is not None:
                    raw_evidence["linked_list_traversal"].append(traversal)

        for child in ast.iter_child_nodes(node):
            _visit_py(child, next_class)

    _visit_py(tree)

    evidence = {cid: items for cid, items in raw_evidence.items() if items}
    for items in evidence.values():
        items.sort(key=lambda item: (item["start_line"], item["end_line"]))

    return {
        "status": analysis["status"],
        "message": analysis["message"],
        "line": analysis["line"],
        "concepts": [cid for cid in enabled_ids if cid in evidence],
        "evidence": evidence,
    }


def detect_concepts(source_code: str, language: str = "python") -> list[str]:
    """Return enabled concept IDs supported by static AST/CST evidence."""
    return extract_code_evidence(source_code, language=language)["concepts"]
