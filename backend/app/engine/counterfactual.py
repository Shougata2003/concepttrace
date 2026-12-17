import ast
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from app.analyzers.multilang_analyzer import (
    _TRAVERSAL_LOOP_TYPES,
    _find_loop_condition_and_body,
    analyze_source_code,
    get_ts_parser,
)
from app.core.security import safe_ast_parse, safe_ast_unparse

TEMPLATES_PATH: Final[Path] = (
    Path(__file__).resolve().parent.parent / "data" / "question_templates.json"
)


@lru_cache(maxsize=1)
def _load_templates() -> tuple[dict[str, Any], ...]:
    """Load controlled question templates from question_templates.json."""
    raw = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))
    return tuple(raw)


def _get_template_map() -> dict[str, dict[str, Any]]:
    return {item["template_id"]: item for item in _load_templates()}


def _is_none_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _matches_pointer_attr_condition(
    test: ast.expr,
    pointer_var: str,
    next_attr: str,
) -> bool:
    """Return True if `test` is `<ptr>.<attr> is not None`, `!= None`, or truthy `<ptr>.<attr>`."""
    target: ast.expr | None = test
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        if not isinstance(test.ops[0], (ast.IsNot, ast.NotEq)):
            return False
        left, right = test.left, test.comparators[0]
        if _is_none_constant(right):
            target = left
        elif _is_none_constant(left):
            target = right
        else:
            return False

    return (
        isinstance(target, ast.Attribute)
        and target.attr == next_attr
        and isinstance(target.value, ast.Name)
        and target.value.id == pointer_var
    )


def _is_pointer_advance_stmt(stmt: ast.stmt, pointer_var: str, next_attr: str) -> bool:
    """Return True if `stmt` assigns `pointer_var = pointer_var.<next_attr>`."""
    targets: list[ast.expr] = []
    value: ast.expr | None = None

    if isinstance(stmt, ast.Assign):
        targets = stmt.targets
        value = stmt.value
    elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        targets = [stmt.target]
        value = stmt.value

    if value is None or not isinstance(value, ast.Attribute):
        return False
    if value.attr != next_attr:
        return False
    if not isinstance(value.value, ast.Name) or value.value.id != pointer_var:
        return False
    return any(isinstance(t, ast.Name) and t.id == pointer_var for t in targets)


class WhilePointerConditionTransformer(ast.NodeTransformer):
    """Mutate `while <ptr>.<attr> ...` to `while <ptr> is not None:`."""

    def __init__(self, pointer_var: str, next_attr: str, target_line: int | None = None) -> None:
        self.pointer_var = pointer_var
        self.next_attr = next_attr
        self.target_line = target_line
        self.applied = False

    def visit_While(self, node: ast.While) -> ast.AST:
        node = self.generic_visit(node)  # type: ignore[assignment]
        if self.target_line is not None and node.lineno != self.target_line:
            return node

        if _matches_pointer_attr_condition(node.test, self.pointer_var, self.next_attr):
            node.test = ast.Compare(
                left=ast.Name(id=self.pointer_var, ctx=ast.Load()),
                ops=[ast.IsNot()],
                comparators=[ast.Constant(value=None)],
            )
            self.applied = True
        return node


class RemovePointerAdvanceTransformer(ast.NodeTransformer):
    """Remove `<ptr> = <ptr>.<next_attr>` from the target `while` loop body."""

    def __init__(self, pointer_var: str, next_attr: str, target_line: int | None = None) -> None:
        self.pointer_var = pointer_var
        self.next_attr = next_attr
        self.target_line = target_line
        self.applied = False

    def _strip_body(self, stmts: list[ast.stmt]) -> tuple[list[ast.stmt], bool]:
        kept: list[ast.stmt] = []
        removed_any = False
        for stmt in stmts:
            if _is_pointer_advance_stmt(stmt, self.pointer_var, self.next_attr):
                removed_any = True
                continue
            if isinstance(stmt, (ast.If, ast.Try, ast.With)):
                if hasattr(stmt, "body") and isinstance(stmt.body, list):
                    stmt.body, sub_removed = self._strip_body(stmt.body)
                    removed_any = removed_any or sub_removed
                if hasattr(stmt, "orelse") and isinstance(stmt.orelse, list) and stmt.orelse:
                    stmt.orelse, sub_removed = self._strip_body(stmt.orelse)
                    removed_any = removed_any or sub_removed
            kept.append(stmt)

        if removed_any and not kept:
            kept.append(ast.Pass())
        return kept, removed_any

    def visit_While(self, node: ast.While) -> ast.AST:
        node = self.generic_visit(node)  # type: ignore[assignment]
        if self.target_line is not None and node.lineno != self.target_line:
            return node

        new_body, removed = self._strip_body(node.body)
        if removed:
            node.body = new_body
            self.applied = True
        return node


class RangeLenMinusOneTransformer(ast.NodeTransformer):
    """Mutate `range(len(<seq>) - 1)` to `range(len(<seq>))` in a `for` loop."""

    def __init__(self, seq_var: str | None = None, target_line: int | None = None) -> None:
        self.seq_var = seq_var
        self.target_line = target_line
        self.applied = False

    def visit_For(self, node: ast.For) -> ast.AST:
        node = self.generic_visit(node)  # type: ignore[assignment]
        if self.target_line is not None and node.lineno != self.target_line:
            return node

        iter_node = node.iter
        if not (
            isinstance(iter_node, ast.Call)
            and isinstance(iter_node.func, ast.Name)
            and iter_node.func.id == "range"
            and len(iter_node.args) == 1
        ):
            return node

        bound = iter_node.args[0]
        if not (
            isinstance(bound, ast.BinOp)
            and isinstance(bound.op, ast.Sub)
            and isinstance(bound.right, ast.Constant)
            and bound.right.value == 1
        ):
            return node

        len_call = bound.left
        if not (
            isinstance(len_call, ast.Call)
            and isinstance(len_call.func, ast.Name)
            and len_call.func.id == "len"
            and len(len_call.args) == 1
            and isinstance(len_call.args[0], ast.Name)
        ):
            return node

        matched_seq = len_call.args[0].id
        if self.seq_var is not None and matched_seq != self.seq_var:
            return node

        iter_node.args[0] = len_call
        self.applied = True
        return node


def _normalize_evidence_item(evidence_item: dict[str, Any]) -> dict[str, Any]:
    """Normalize Milestone 1 flat items and `{concept, start_line, end_line, snippet, metadata}` items."""
    if not isinstance(evidence_item, dict) or not evidence_item:
        raise ValueError("Missing required AST evidence item.")

    start_line = evidence_item.get("start_line")
    end_line = evidence_item.get("end_line")
    if not isinstance(start_line, int) or not isinstance(end_line, int) or start_line < 1 or end_line < start_line:
        raise ValueError("Evidence item must include valid integer `start_line` and `end_line`.")

    metadata_raw = evidence_item.get("metadata")
    metadata: dict[str, Any] = dict(metadata_raw) if isinstance(metadata_raw, dict) else {}
    for key in (
        "language",
        "pointer_variable",
        "ptr",
        "next_attribute",
        "next_attr",
        "advances_pointer",
        "loop_type",
        "name",
        "func_name",
        "qualified_name",
        "class_name",
        "has_return",
        "has_value_return",
        "has_loop",
        "is_void",
        "is_override",
        "is_async",
        "seq",
        "sequence",
    ):
        if key in evidence_item and key not in metadata:
            metadata[key] = evidence_item[key]

    concept = evidence_item.get("concept")
    if not concept:
        if "pointer_variable" in metadata or "next_attribute" in metadata:
            concept = "linked_list_traversal"
        elif "loop_type" in metadata or "seq" in metadata or "sequence" in metadata:
            concept = "loops"
        elif "name" in metadata or "func_name" in metadata:
            concept = "functions"

    if not isinstance(concept, str) or not concept.strip():
        raise ValueError("Evidence item is missing `concept` and could not be inferred from metadata.")

    snippet = evidence_item.get("snippet")
    if not isinstance(snippet, str) or not snippet.strip():
        raise ValueError("Evidence item must include a non-empty `snippet`.")

    return {
        "concept": concept,
        "language": str(metadata.get("language") or "").strip().lower() or None,
        "start_line": start_line,
        "end_line": end_line,
        "snippet": snippet,
        "metadata": metadata,
    }


def _extract_bindings(metadata: dict[str, Any], required_bindings: list[str]) -> dict[str, str]:
    """Extract and validate required template variable bindings from evidence metadata."""
    aliases: dict[str, tuple[str, ...]] = {
        "ptr": ("ptr", "pointer_variable"),
        "next_attr": ("next_attr", "next_attribute"),
        "seq": ("seq", "sequence"),
        "func_name": ("func_name", "name"),
    }

    bindings: dict[str, str] = {}
    missing: list[str] = []
    for key in required_bindings:
        candidate_keys = aliases.get(key, (key,))
        val = next(
            (metadata[k] for k in candidate_keys if isinstance(metadata.get(k), str) and metadata[k].strip()),
            None,
        )
        if val is None:
            missing.append(key)
        else:
            bindings[key] = val

    if missing:
        raise ValueError(
            f"Missing required variable bindings in evidence metadata: {', '.join(missing)}."
        )
    return bindings


def _infer_function_traits(metadata: dict[str, Any], snippet: str) -> dict[str, Any]:
    """Infer function applicability traits from metadata with snippet fallback."""
    has_return = metadata.get("has_return")
    if has_return is None:
        has_return = bool(re.search(r"\breturn\b", snippet))
    has_value_return = metadata.get("has_value_return")
    if has_value_return is None:
        has_value_return = bool(re.search(r"\breturn\s+[^\s;}]+", snippet))
    has_loop = metadata.get("has_loop")
    if has_loop is None:
        has_loop = bool(re.search(r"\b(for|while|loop)\b", snippet))
    is_void = metadata.get("is_void")
    if is_void is None:
        first_ln = snippet.splitlines()[0] if snippet else ""
        is_void = bool(re.search(r"\bvoid\b|:\s*void\b", first_ln) or not has_value_return)
    is_override = metadata.get("is_override")
    if is_override is None:
        is_override = bool(re.search(r"@Override\b|\boverride\b", snippet))
    class_name = metadata.get("class_name")
    return {
        "has_return": bool(has_return),
        "has_value_return": bool(has_value_return),
        "has_loop": bool(has_loop),
        "is_void": bool(is_void),
        "is_override": bool(is_override and class_name),
        "class_name": class_name,
    }


def _template_matches_traits(candidate: dict[str, Any], traits: dict[str, Any]) -> bool:
    if candidate.get("concept") != "functions":
        return True
    if candidate.get("requires_oop_override") and not traits.get("is_override"):
        return False
    if candidate.get("requires_return") is True and not traits.get("has_return"):
        return False
    if candidate.get("requires_loop") is True and not traits.get("has_loop"):
        return False
    if candidate.get("requires_void") is True and not traits.get("is_void"):
        return False
    return True


def _select_template(
    concept: str,
    language: str,
    template_id: str | None,
    previous_ids: set[str],
    metadata: dict[str, Any] | None = None,
    snippet: str = "",
) -> dict[str, Any]:
    template_map = _get_template_map()
    traits = _infer_function_traits(metadata or {}, snippet) if concept == "functions" else {}

    if template_id is not None:
        if template_id not in template_map:
            raise ValueError(f"Unknown question template_id: '{template_id}'.")
        if template_id in previous_ids:
            raise ValueError(
                f"Template '{template_id}' was already used in previous_template_ids."
            )
        template = template_map[template_id]
        if template["concept"] != concept:
            raise ValueError(
                f"Template '{template_id}' is for concept '{template['concept']}', "
                f"not '{concept}'."
            )
        tmpl_lang = template.get("language", "python")
        if tmpl_lang is not None and tmpl_lang != language:
            raise ValueError(
                f"Template '{template_id}' targets language '{tmpl_lang}', not '{language}'."
            )
        if not _template_matches_traits(template, traits):
            raise ValueError(
                f"Template '{template_id}' is not applicable to the target function's AST/CST traits."
            )
        return template

    for candidate in _load_templates():
        tmpl_lang = candidate.get("language", "python")
        if (
            candidate["concept"] == concept
            and candidate["template_id"] not in previous_ids
            and (tmpl_lang is None or tmpl_lang == language)
            and _template_matches_traits(candidate, traits)
        ):
            return candidate

    raise ValueError(
        f"No unused question templates remain for concept '{concept}' in '{language}'."
    )


def _apply_python_ast_mutation(
    source_code: str,
    mutation_kind: str,
    bindings: dict[str, str],
    target_line: int,
) -> str:
    """Apply a deterministic Python AST NodeTransformer mutation and verify the result parses."""
    tree = safe_ast_parse(source_code)

    if mutation_kind == "while_ptr_next_to_ptr":
        transformer: ast.NodeTransformer = WhilePointerConditionTransformer(
            pointer_var=bindings["ptr"],
            next_attr=bindings["next_attr"],
            target_line=target_line,
        )
    elif mutation_kind == "remove_ptr_advance":
        transformer = RemovePointerAdvanceTransformer(
            pointer_var=bindings["ptr"],
            next_attr=bindings["next_attr"],
            target_line=target_line,
        )
    elif mutation_kind == "range_len_minus_one_to_len":
        transformer = RangeLenMinusOneTransformer(
            seq_var=bindings["seq"],
            target_line=target_line,
        )
    else:
        raise ValueError(f"Unsupported mutation_kind: '{mutation_kind}'.")

    mutated_tree = transformer.visit(tree)
    if not getattr(transformer, "applied", False):
        raise ValueError(
            f"AST mutation '{mutation_kind}' could not be applied at line {target_line}."
        )

    mutated_code = safe_ast_unparse(mutated_tree)

    try:
        safe_ast_parse(mutated_code)
    except SyntaxError as exc:
        raise ValueError(f"Mutated AST failed syntax verification: {exc}") from exc

    return mutated_code


def _build_cst_replacement_condition(
    language: str,
    cond_text: str,
    ptr: str,
    next_attr: str,
) -> str:
    """Build deterministic condition text for a non-Python CST loop counterfactual."""
    wrapped_parens = cond_text.startswith("(") and cond_text.endswith(")")
    if language == "c":
        expr = f"{ptr} != NULL"
        return f"({expr})" if wrapped_parens else expr
    if language == "cpp":
        expr = f"{ptr} != nullptr"
        return f"({expr})" if wrapped_parens else expr
    if language == "java":
        expr = f"{ptr} != null"
        return f"({expr})" if wrapped_parens else expr
    if language in {"javascript", "typescript"}:
        expr = f"{ptr} !== null"
        return f"({expr})" if wrapped_parens else expr
    if language == "go":
        return f"{ptr} != nil"
    if language == "rust":
        attr_suffix = re.compile(rf"\b{re.escape(ptr)}\.{re.escape(next_attr)}\b")
        if attr_suffix.search(cond_text):
            return attr_suffix.sub(ptr, cond_text, count=1)
        let_match = re.match(
            r"^(let\s+Some\(\s*(?:mut\s+|ref\s+(?:mut\s+)?)?[A-Za-z_]\w*\s*\)\s*=\s*)(.+)$",
            cond_text,
        )
        if let_match:
            return f"{let_match.group(1)}{ptr}.and_then(|n| n.{next_attr})"
        raise ValueError("Unsupported Rust traversal condition for counterfactual mutation.")
    raise ValueError(f"Unsupported language for CST mutation: '{language}'.")


def _apply_cst_mutation(
    source_code: str,
    language: str,
    bindings: dict[str, str],
    target_line: int,
) -> str:
    """Mutate the exact CST condition span at `target_line` and verify zero syntax errors."""
    parser = get_ts_parser(language)
    source_bytes = source_code.encode("utf-8")
    tree = parser.parse(source_bytes)
    if tree.root_node.has_error:
        raise ValueError(f"Cannot mutate {language} source containing syntax errors.")

    loop_types = _TRAVERSAL_LOOP_TYPES.get(language, frozenset())
    target_node = None
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in loop_types and (int(node.start_point[0]) + 1) == target_line:
            target_node = node
            break
        for child in reversed(node.children):
            stack.append(child)

    if target_node is None:
        raise ValueError(f"No {language} traversal loop found at line {target_line}.")

    cond_node, _ = _find_loop_condition_and_body(target_node)
    if cond_node is None or not cond_node.text:
        raise ValueError(f"Loop at line {target_line} has no mutable condition node.")

    cond_text = cond_node.text.decode("utf-8", errors="replace").strip()
    replacement = _build_cst_replacement_condition(
        language=language,
        cond_text=cond_text,
        ptr=bindings["ptr"],
        next_attr=bindings["next_attr"],
    )

    mutated_bytes = (
        source_bytes[: cond_node.start_byte]
        + replacement.encode("utf-8")
        + source_bytes[cond_node.end_byte :]
    )
    re_tree = parser.parse(mutated_bytes)
    if re_tree.root_node.has_error:
        raise ValueError(f"Mutated {language} source failed Tree-sitter syntax verification.")

    return mutated_bytes.decode("utf-8")


def generate_grounded_question(
    source_code: str,
    evidence_item: dict[str, Any],
    template_id: str | None = None,
    previous_template_ids: list[str] | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    """Generate a deterministic, AST/CST-grounded probe question from validated evidence."""
    normalized = _normalize_evidence_item(evidence_item)

    resolved_lang = (language or normalized.get("language") or "").strip().lower()
    if not resolved_lang and template_id is not None:
        tmpl_match = _get_template_map().get(template_id)
        if tmpl_match and tmpl_match.get("language"):
            resolved_lang = str(tmpl_match["language"]).lower()
    if not resolved_lang:
        resolved_lang = "python"

    analysis = analyze_source_code(source_code, language=resolved_lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        raise ValueError(f"Cannot generate question for invalid source: {analysis['message']}")

    lines: list[str] = analysis["lines"]
    start_line: int = normalized["start_line"]
    end_line: int = normalized["end_line"]
    if end_line > len(lines):
        raise ValueError(
            f"Evidence span {start_line}-{end_line} exceeds source line count ({len(lines)})."
        )

    previous_ids = set(previous_template_ids or [])
    template = _select_template(
        concept=normalized["concept"],
        language=resolved_lang,
        template_id=template_id,
        previous_ids=previous_ids,
        metadata=normalized["metadata"],
        snippet=normalized.get("snippet", ""),
    )
    bindings = _extract_bindings(normalized["metadata"], template["required_bindings"])

    mutated_code: str | None = None
    if template.get("requires_mutation"):
        mutation_kind = template.get("mutation_kind")
        if not isinstance(mutation_kind, str):
            raise ValueError(f"Template '{template['template_id']}' is missing mutation_kind.")
        if resolved_lang == "python":
            mutated_code = _apply_python_ast_mutation(
                source_code=source_code,
                mutation_kind=mutation_kind,
                bindings=bindings,
                target_line=start_line,
            )
        else:
            mutated_code = _apply_cst_mutation(
                source_code=source_code,
                language=resolved_lang,
                bindings=bindings,
                target_line=start_line,
            )

    prompt = template["prompt_template"].format(**bindings)
    followup_raw = template.get("followup_trace_prompt")
    followup_trace_prompt = followup_raw.format(**bindings) if isinstance(followup_raw, str) else None

    rubric_invariants = [
        {
            "id": inv["id"],
            "description": inv["description"].format(**bindings),
        }
        for inv in template.get("rubric_invariants", [])
    ]

    return {
        "template_id": template["template_id"],
        "concept": normalized["concept"],
        "language": resolved_lang,
        "question_type": template["question_type"],
        "prompt": prompt,
        "followup_trace_prompt": followup_trace_prompt,
        "visual_trace": template.get("visual_trace"),
        "original_code": source_code,
        "original_snippet": normalized["snippet"],
        "mutated_code": mutated_code,
        "rubric_invariants": rubric_invariants,
        "source_span": {
            "start_line": start_line,
            "end_line": end_line,
        },
        "bindings": bindings,
    }
