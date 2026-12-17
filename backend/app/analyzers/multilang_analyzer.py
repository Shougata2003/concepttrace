import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import tree_sitter
import tree_sitter_language_pack as tlp

from app.analyzers.python_parser import analyze_python_code
from app.core.security import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    SubmissionValidationError,
    validate_source_submission,
)

SUPPORTED_LANGUAGES: Final[list[str]] = [
    "python",
    "c",
    "cpp",
    "java",
    "javascript",
    "rust",
    "go",
    "typescript",
]

CONCEPTS_PATH: Final[Path] = Path(__file__).resolve().parent.parent / "data" / "concepts.json"

_FUNCTION_NODE_TYPES: Final[dict[str, frozenset[str]]] = {
    "c": frozenset({"function_definition"}),
    "cpp": frozenset({"function_definition"}),
    "java": frozenset({"method_declaration", "constructor_declaration"}),
    "javascript": frozenset({"function_declaration", "method_definition", "arrow_function"}),
    "typescript": frozenset({"function_declaration", "method_definition", "arrow_function"}),
    "rust": frozenset({"function_item"}),
    "go": frozenset({"function_declaration", "method_declaration"}),
}

_LOOP_NODE_TYPES: Final[frozenset[str]] = frozenset(
    {
        "while_statement",
        "for_statement",
        "do_statement",
        "for_in_statement",
        "enhanced_for_statement",
        "while_expression",
        "for_expression",
        "loop_expression",
    }
)

_TRAVERSAL_LOOP_TYPES: Final[dict[str, frozenset[str]]] = {
    "c": frozenset({"while_statement"}),
    "cpp": frozenset({"while_statement"}),
    "java": frozenset({"while_statement"}),
    "javascript": frozenset({"while_statement"}),
    "typescript": frozenset({"while_statement"}),
    "rust": frozenset({"while_expression"}),
    "go": frozenset({"for_statement"}),
}

_NEXT_ATTR_PATTERNS: Final[dict[str, re.Pattern[str]]] = {
    "c": re.compile(
        r"\b([A-Za-z_]\w*)\s*(?:->|\.)\s*(next|next_node|nxt)\b(?:\s*!=\s*(?:NULL|0))?"
    ),
    "cpp": re.compile(
        r"\b([A-Za-z_]\w*)\s*(?:->|\.)\s*(next|next_node|nxt)\b(?:\s*!=\s*(?:nullptr|NULL|0))?"
    ),
    "java": re.compile(
        r"\b([A-Za-z_]\w*)\.(next|next_node|nxt)\b(?:\s*!=\s*null)?"
    ),
    "javascript": re.compile(
        r"\b([A-Za-z_]\w*)\.(next|next_node|nxt)\b(?:\s*!==?\s*(?:null|undefined))?"
    ),
    "typescript": re.compile(
        r"\b([A-Za-z_]\w*)\.(next|next_node|nxt)\b(?:\s*!==?\s*(?:null|undefined))?"
    ),
    "go": re.compile(
        r"\b([A-Za-z_]\w*)\.(Next|next|next_node|nxt)\b(?:\s*!=\s*nil)?"
    ),
    "rust": re.compile(
        r"\b([A-Za-z_]\w*)\.(next|next_node|nxt)\b"
    ),
}

_RUST_WHILE_LET_RE: Final[re.Pattern[str]] = re.compile(
    r"let\s+Some\(\s*(?:mut\s+|ref\s+(?:mut\s+)?)?([A-Za-z_]\w*)\s*\)\s*=\s*(.+)"
)


@lru_cache(maxsize=1)
def _load_enabled_concept_ids() -> tuple[str, ...]:
    raw = json.loads(CONCEPTS_PATH.read_text(encoding="utf-8"))
    return tuple(item["id"] for item in raw if item.get("enabled") is True)


@lru_cache(maxsize=16)
def get_ts_parser(language: str) -> tree_sitter.Parser:
    """Return a Tree-sitter parser for a non-Python supported language."""
    if hasattr(tlp, "get_parser"):
        return tlp.get_parser(language)  # type: ignore[no-any-return]
    return tree_sitter.Parser(tlp.get_language(language))


def _validate_cst_limits(root: tree_sitter.Node) -> tuple[int, int]:
    """Iteratively check Tree-sitter CST node count and nesting depth caps."""
    node_count = 0
    max_depth = 0
    stack: list[tuple[tree_sitter.Node, int]] = [(root, 1)]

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
        for child in node.children:
            stack.append((child, depth + 1))

    return node_count, max_depth


def _find_first_error_line(root: tree_sitter.Node) -> int:
    """Locate the 1-indexed line number of the first CST syntax error node."""
    stack: list[tree_sitter.Node] = [root]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing or node.type == "ERROR":
            return int(node.start_point[0]) + 1
        for child in reversed(node.children):
            if child.has_error or child.is_error or child.is_missing:
                stack.append(child)
    return int(root.start_point[0]) + 1


def _extract_snippet(lines: list[str], start_line: int, end_line: int) -> str:
    return "\n".join(lines[start_line - 1 : end_line])


_CLASS_CONTAINER_NODE_TYPES: Final[frozenset[str]] = frozenset(
    {
        "class_declaration",
        "class_specifier",
        "struct_specifier",
        "struct_item",
        "impl_item",
        "interface_declaration",
    }
)


def _extract_class_name(node: tree_sitter.Node) -> str | None:
    """Extract enclosing class, struct, interface, or impl type identifier."""
    for field in ("name", "type"):
        child = node.child_by_field_name(field)
        if child is not None and child.text:
            text = child.text.decode("utf-8", errors="replace").strip()
            if text:
                return text.split("<", 1)[0].strip()
    for child in node.children:
        if child.type in {"identifier", "type_identifier"} and child.text:
            return child.text.decode("utf-8", errors="replace").strip()
    return None


def _inspect_cst_function_traits(
    node: tree_sitter.Node,
    func_types: frozenset[str],
    snippet: str,
    lines: list[str],
    start_line: int,
) -> dict[str, bool]:
    """Inspect CST descendants and signature for return, loop, void, and override traits."""
    has_return = False
    has_value_return = False
    has_loop = False

    stack: list[tree_sitter.Node] = list(node.children)
    while stack:
        cur = stack.pop()
        ctype = cur.type
        if ctype in func_types or ctype in _CLASS_CONTAINER_NODE_TYPES:
            continue
        if ctype in _LOOP_NODE_TYPES:
            has_loop = True
        elif ctype in {"return_statement", "return_expression"}:
            has_return = True
            named_kids = [c for c in cur.children if c.is_named]
            if named_kids:
                has_value_return = True
        stack.extend(cur.children)

    header_line = lines[start_line - 1] if 1 <= start_line <= len(lines) else ""
    prev_line = lines[start_line - 2] if start_line >= 2 else ""
    sig_text = f"{prev_line}\n{header_line}"
    is_override = bool(re.search(r"@Override\b|\boverride\b", f"{sig_text}\n{snippet.splitlines()[0] if snippet else ''}"))
    is_void = bool(
        re.search(r"\bvoid\b|:\s*void\b", header_line)
        or (not has_value_return and not has_return)
    )
    return {
        "has_return": has_return,
        "has_value_return": has_value_return,
        "has_loop": has_loop,
        "is_void": is_void,
        "is_override": is_override,
    }


def _extract_function_name(node: tree_sitter.Node, language: str) -> str:
    """Extract the declared function or method identifier from a CST node."""
    if language in {"c", "cpp"}:
        declarator = node.child_by_field_name("declarator")
        while declarator is not None:
            if declarator.type in {"identifier", "field_identifier", "qualified_identifier"}:
                return declarator.text.decode("utf-8", errors="replace")
            next_decl = declarator.child_by_field_name("declarator")
            if next_decl is not None:
                declarator = next_decl
                continue
            ident = next(
                (c for c in declarator.children if c.type in {"identifier", "field_identifier"}),
                None,
            )
            if ident is not None:
                return ident.text.decode("utf-8", errors="replace")
            break
    else:
        name_node = node.child_by_field_name("name")
        if name_node is not None and name_node.text:
            return name_node.text.decode("utf-8", errors="replace")

    for child in node.children:
        if child.type in {"identifier", "property_identifier", "field_identifier"} and child.text:
            return child.text.decode("utf-8", errors="replace")
    return "<anonymous>"


def _find_loop_condition_and_body(
    node: tree_sitter.Node,
) -> tuple[tree_sitter.Node | None, tree_sitter.Node | None]:
    """Locate the condition/header CST node and body block CST node of a loop."""
    condition = node.child_by_field_name("condition")
    body = node.child_by_field_name("body")

    if condition is None and node.type == "while_expression":
        condition = next(
            (c for c in node.children if c.type == "let_condition"),
            None,
        )
    if condition is None and node.type == "for_statement":
        condition = next(
            (
                c
                for c in node.children
                if c.is_named and c.type not in {"block", "for_clause", "range_clause"}
            ),
            None,
        )
    if body is None:
        body = next(
            (
                c
                for c in node.children
                if c.type in {"compound_statement", "block", "statement_block"}
            ),
            None,
        )
    return condition, body


def _check_body_advances_pointer(
    body_text: str,
    ptr_var: str,
    next_attr: str,
    alias_var: str | None = None,
) -> bool:
    """Return True if the loop body assigns `ptr = <ptr|alias>(->|.)<next_attr>`."""
    sources = [re.escape(ptr_var)]
    if alias_var:
        sources.append(re.escape(alias_var))
    src_pattern = "|".join(sources)
    advance_re = re.compile(
        rf"\b{re.escape(ptr_var)}\s*=\s*(?:{src_pattern})\s*(?:->|\.)\s*{re.escape(next_attr)}\b"
    )
    return bool(advance_re.search(body_text))


def _match_cst_linked_list_traversal(
    node: tree_sitter.Node,
    language: str,
    lines: list[str],
) -> dict[str, Any] | None:
    """Match linked-list pointer traversal conditions across C/C++/Java/JS/TS/Rust/Go."""
    cond_node, body_node = _find_loop_condition_and_body(node)
    if cond_node is None or body_node is None or not cond_node.text or not body_node.text:
        return None

    cond_text = cond_node.text.decode("utf-8", errors="replace").strip()
    body_text = body_node.text.decode("utf-8", errors="replace")

    ptr_var: str | None = None
    next_attr: str | None = None
    alias_var: str | None = None
    advances_pointer = False

    if language == "rust":
        let_match = _RUST_WHILE_LET_RE.search(cond_text)
        if let_match:
            alias_var = let_match.group(1)
            rhs = let_match.group(2).strip()
            attr_match = _NEXT_ATTR_PATTERNS["rust"].search(rhs)
            if attr_match:
                ptr_var = attr_match.group(1)
                next_attr = attr_match.group(2)
            else:
                ident_match = re.match(r"^([A-Za-z_]\w*)$", rhs.lstrip("&"))
                if ident_match:
                    ptr_var = ident_match.group(1)
                    if _check_body_advances_pointer(body_text, ptr_var, "next", alias_var):
                        next_attr = "next"
            if ptr_var and next_attr:
                advances_pointer = _check_body_advances_pointer(
                    body_text, ptr_var, next_attr, alias_var
                )
    else:
        pattern = _NEXT_ATTR_PATTERNS.get(language)
        if pattern:
            match = pattern.search(cond_text)
            if match:
                ptr_var = match.group(1)
                next_attr = match.group(2)
                advances_pointer = _check_body_advances_pointer(body_text, ptr_var, next_attr)
            else:
                # Handle `while (temp != NULL)` / `for temp != nil` when body advances `temp = temp->next`.
                ptr_only_match = re.search(
                    r"\b([A-Za-z_]\w*)\b(?:\s*!==?\s*(?:NULL|nullptr|null|nil|undefined|0))?",
                    cond_text,
                )
                if ptr_only_match:
                    candidate_ptr = ptr_only_match.group(1)
                    for candidate_attr in ("next", "Next", "next_node", "nxt"):
                        if _check_body_advances_pointer(body_text, candidate_ptr, candidate_attr):
                            ptr_var = candidate_ptr
                            next_attr = candidate_attr
                            advances_pointer = True
                            break

    if not ptr_var or not next_attr:
        return None

    start_line = int(node.start_point[0]) + 1
    end_line = int(node.end_point[0]) + 1
    return {
        "language": language,
        "pointer_variable": ptr_var,
        "next_attribute": next_attr,
        "advances_pointer": advances_pointer,
        "condition_text": cond_text,
        "condition_start_byte": int(cond_node.start_byte),
        "condition_end_byte": int(cond_node.end_byte),
        "start_line": start_line,
        "end_line": end_line,
        "snippet": _extract_snippet(lines, start_line, end_line),
        "confidence": 0.95 if advances_pointer else 0.7,
    }


def analyze_source_code(source_code: str, language: str = "python") -> dict[str, Any]:
    """Statically validate and parse source code in any of the 8 supported languages."""
    lang = language.strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        return {
            "status": "validation_error",
            "message": (
                f"Unsupported language '{language}'. "
                f"Supported languages: {', '.join(SUPPORTED_LANGUAGES)}."
            ),
            "line": None,
            "tree": None,
            "lines": source_code.splitlines() if isinstance(source_code, str) else [],
            "language": lang,
        }

    if lang == "python":
        result = analyze_python_code(source_code)
        return {**result, "language": "python"}

    lines = source_code.splitlines() if isinstance(source_code, str) else []
    try:
        lines = validate_source_submission(source_code)
        parser = get_ts_parser(lang)
        tree = parser.parse(source_code.encode("utf-8"))
        if tree.root_node.has_error:
            err_line = _find_first_error_line(tree.root_node)
            return {
                "status": "syntax_error",
                "message": f"Syntax error in {lang} source at line {err_line}.",
                "line": err_line,
                "tree": None,
                "lines": lines,
                "language": lang,
            }
        _validate_cst_limits(tree.root_node)
    except SubmissionValidationError as exc:
        return {
            "status": "validation_error",
            "message": str(exc),
            "line": None,
            "tree": None,
            "lines": lines,
            "language": lang,
        }
    except (RecursionError, MemoryError, ValueError) as exc:
        return {
            "status": "validation_error",
            "message": f"Source code violates static CST parser safety limits: {exc}",
            "line": None,
            "tree": None,
            "lines": lines,
            "language": lang,
        }

    return {
        "status": "ok",
        "message": "Code parsed successfully.",
        "line": None,
        "tree": tree,
        "lines": lines,
        "language": lang,
    }


def extract_multilang_evidence(source_code: str, language: str = "python") -> dict[str, Any]:
    """Extract AST/CST-backed evidence for enabled concepts in any supported language."""
    lang = language.strip().lower()
    if lang == "python":
        from app.analyzers.concept_detector import extract_code_evidence

        return extract_code_evidence(source_code, language="python")

    analysis = analyze_source_code(source_code, language=lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        return {
            "status": analysis["status"],
            "message": analysis["message"],
            "line": analysis["line"],
            "language": lang,
            "concepts": [],
            "evidence": {},
        }

    tree: tree_sitter.Tree = analysis["tree"]
    lines: list[str] = analysis["lines"]
    enabled_ids = _load_enabled_concept_ids()
    raw_evidence: dict[str, list[dict[str, Any]]] = {cid: [] for cid in enabled_ids}

    func_types = _FUNCTION_NODE_TYPES.get(lang, frozenset())
    traversal_loop_types = _TRAVERSAL_LOOP_TYPES.get(lang, frozenset())

    stack: list[tuple[tree_sitter.Node, str | None]] = [(tree.root_node, None)]
    while stack:
        node, enclosing_class = stack.pop()
        ntype = node.type
        next_class = _extract_class_name(node) if ntype in _CLASS_CONTAINER_NODE_TYPES else enclosing_class

        if "functions" in raw_evidence and ntype in func_types:
            start_line = int(node.start_point[0]) + 1
            end_line = int(node.end_point[0]) + 1
            fn_name = _extract_function_name(node, lang)
            snippet = _extract_snippet(lines, start_line, end_line)
            traits = _inspect_cst_function_traits(node, func_types, snippet, lines, start_line)
            qualified_name = f"{enclosing_class}.{fn_name}" if enclosing_class else fn_name
            raw_evidence["functions"].append(
                {
                    "language": lang,
                    "name": fn_name,
                    "qualified_name": qualified_name,
                    "class_name": enclosing_class,
                    "is_async": False,
                    "start_line": start_line,
                    "end_line": end_line,
                    "snippet": snippet,
                    "confidence": 1.0,
                    **traits,
                }
            )
        elif ntype in _LOOP_NODE_TYPES:
            start_line = int(node.start_point[0]) + 1
            end_line = int(node.end_point[0]) + 1
            if "loops" in raw_evidence:
                loop_type = (
                    "while"
                    if "while" in ntype
                    else "do_while"
                    if "do" in ntype
                    else "for"
                    if "for" in ntype
                    else "loop"
                )
                raw_evidence["loops"].append(
                    {
                        "language": lang,
                        "loop_type": loop_type,
                        "start_line": start_line,
                        "end_line": end_line,
                        "snippet": _extract_snippet(lines, start_line, end_line),
                        "confidence": 1.0,
                    }
                )
            if "linked_list_traversal" in raw_evidence and ntype in traversal_loop_types:
                traversal = _match_cst_linked_list_traversal(node, lang, lines)
                if traversal is not None:
                    raw_evidence["linked_list_traversal"].append(traversal)

        for child in reversed(node.children):
            stack.append((child, next_class))

    evidence = {cid: items for cid, items in raw_evidence.items() if items}
    for items in evidence.values():
        items.sort(key=lambda item: (item["start_line"], item["end_line"]))

    return {
        "status": "ok",
        "message": analysis["message"],
        "line": None,
        "language": lang,
        "concepts": [cid for cid in enabled_ids if cid in evidence],
        "evidence": evidence,
    }
