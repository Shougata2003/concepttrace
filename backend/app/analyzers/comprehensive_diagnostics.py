import ast
import builtins
import re
from typing import Any, Final

from app.analyzers.multilang_analyzer import (
    SUPPORTED_LANGUAGES,
    analyze_source_code,
    extract_multilang_evidence,
)
from app.engine.execution_simulator import (
    _DECL_STMT_RE,
    _build_multilang_structure_report,
    _extract_python_structure_report,
    _parse_array_decl_dims,
    _parse_c_style_decl_items,
    _split_top_level_args,
)

_PYTHON_BUILTINS: Final[frozenset[str]] = frozenset(dir(builtins))


def _syntax_fix_hint(message: str, language: str) -> str:
    lowered = message.lower()
    if "expected ':'" in lowered:
        return "Add a colon `:` at the end of the function, loop, or `if`/`else` header."
    if "was never closed" in lowered or "unexpected eof" in lowered or "unterminated" in lowered:
        return "Check for a missing closing parenthesis `)`, bracket `]`, brace `}`, or quote."
    if "indent" in lowered:
        return "Align indentation consistently (use 4 spaces per block level in Python)."
    if language in {"c", "cpp", "java", "rust"}:
        return "Check for missing semicolons `;`, unmatched braces `{ }`, or incomplete expressions on this line."
    return "Inspect the syntax near the highlighted line for typos, missing delimiters, or incomplete statements."


def _check_python_semantics(tree: ast.Module, lines: list[str]) -> list[dict[str, Any]]:
    """Run static semantic checks on a valid Python AST."""
    issues: list[dict[str, Any]] = []

    def _walk_block_unreachable(stmts: list[ast.stmt]) -> None:
        terminated_line: int | None = None
        for stmt in stmts:
            if terminated_line is not None:
                issues.append(
                    {
                        "line": stmt.lineno,
                        "category": "Unreachable Code",
                        "severity": "warning",
                        "message": f"Statement on line {stmt.lineno} is unreachable after terminal control flow on line {terminated_line}.",
                        "fix_hint": "Remove dead statements after `return`, `break`, or `continue`, or move them before the exit statement.",
                    }
                )
                break
            if isinstance(stmt, (ast.Return, ast.Break, ast.Continue, ast.Raise)):
                terminated_line = stmt.lineno
            elif isinstance(stmt, ast.If):
                _walk_block_unreachable(stmt.body)
                _walk_block_unreachable(stmt.orelse)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                _walk_block_unreachable(stmt.body)
                _walk_block_unreachable(stmt.orelse)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _walk_block_unreachable(stmt.body)
            elif isinstance(stmt, ast.ClassDef):
                for item in stmt.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _walk_block_unreachable(item.body)

    _walk_block_unreachable(tree.body)

    # Check loops for infinite-loop risks.
    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            cond_src = ast.unparse(node.test)
            has_exit = any(isinstance(sub, (ast.Break, ast.Return)) for sub in ast.walk(node))
            if isinstance(node.test, ast.Constant) and node.test.value is True and not has_exit:
                issues.append(
                    {
                        "line": node.lineno,
                        "category": "Infinite Loop Risk",
                        "severity": "warning",
                        "message": "`while True:` loop has no `break` or `return` exit statement.",
                        "fix_hint": "Add a termination condition or a `break` / `return` path inside the loop body.",
                    }
                )
            else:
                cond_vars = {
                    sub.id
                    for sub in ast.walk(node.test)
                    if isinstance(sub, ast.Name) and sub.id not in _PYTHON_BUILTINS
                }
                assigned_in_body: set[str] = set()
                for sub in ast.walk(node):
                    if sub is node.test:
                        continue
                    if isinstance(sub, ast.Assign):
                        for t in sub.targets:
                            if isinstance(t, ast.Name):
                                assigned_in_body.add(t.id)
                    elif isinstance(sub, ast.AugAssign) and isinstance(sub.target, ast.Name):
                        assigned_in_body.add(sub.target.id)
                    elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                        if isinstance(sub.func.value, ast.Name):
                            assigned_in_body.add(sub.func.value.id)

                if cond_vars and not (cond_vars & assigned_in_body) and not has_exit:
                    primary_var = sorted(cond_vars)[0]
                    hint = (
                        f"Advance `{primary_var} = {primary_var}.next` inside the loop so traversal terminates."
                        if "next" in cond_src or any(v in primary_var.lower() for v in ("temp", "curr", "node", "ptr", "head"))
                        else f"Update `{primary_var}` inside the loop or add a `break`/`return` path."
                    )
                    issues.append(
                        {
                            "line": node.lineno,
                            "category": "Infinite Loop Risk",
                            "severity": "warning",
                            "message": f"Loop checks `{cond_src}` but `{primary_var}` is never updated inside the loop body.",
                            "fix_hint": hint,
                        }
                    )

    # Check chained `.next.<attr>` accesses that lack an enclosing `.next` guard.
    reported_null_lines: set[int] = set()

    def _scan_expr_null_deref(expr: ast.AST, guarded_next_attrs: set[str]) -> None:
        for sub in ast.walk(expr):
            if (
                isinstance(sub, ast.Attribute)
                and isinstance(sub.value, ast.Attribute)
                and sub.value.attr in {"next", "next_node", "nxt"}
                and sub.value.attr not in guarded_next_attrs
                and sub.lineno not in reported_null_lines
            ):
                reported_null_lines.add(sub.lineno)
                issues.append(
                    {
                        "line": sub.lineno,
                        "category": "Null Pointer Risk",
                        "severity": "warning",
                        "message": f"Chained access `.{sub.value.attr}.{sub.attr}` may raise `AttributeError` when `.{sub.value.attr}` is `None`.",
                        "fix_hint": f"Verify `.{sub.value.attr} is not None` before accessing `.{sub.attr}`.",
                    }
                )

    def _walk_null_derefs(stmts: list[ast.stmt], guarded_next_attrs: set[str]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.While, ast.If)):
                _scan_expr_null_deref(stmt.test, guarded_next_attrs)
                cond_src = ast.unparse(stmt.test)
                body_guards = set(guarded_next_attrs)
                for attr_name in ("next", "next_node", "nxt"):
                    if f".{attr_name}" in cond_src:
                        body_guards.add(attr_name)
                _walk_null_derefs(stmt.body, body_guards)
                _walk_null_derefs(stmt.orelse, guarded_next_attrs)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                _scan_expr_null_deref(stmt.iter, guarded_next_attrs)
                _walk_null_derefs(stmt.body, guarded_next_attrs)
                _walk_null_derefs(stmt.orelse, guarded_next_attrs)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _walk_null_derefs(stmt.body, set())
            elif isinstance(stmt, ast.ClassDef):
                _walk_null_derefs(stmt.body, set())
            else:
                _scan_expr_null_deref(stmt, guarded_next_attrs)

    _walk_null_derefs(tree.body, set())

    # Scope-aware check for undefined / uninitialized variables.
    defined_globals: set[str] = set(_PYTHON_BUILTINS)
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined_globals.add(stmt.name)
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                defined_globals.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                defined_globals.add(alias.asname or alias.name)

    def _collect_targets(target: ast.AST, scope: set[str]) -> None:
        if isinstance(target, ast.Name):
            scope.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for el in target.elts:
                _collect_targets(el, scope)

    def _check_block_vars(stmts: list[ast.stmt], scope: set[str]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_scope = set(scope)
                for arg in stmt.args.args + stmt.args.kwonlyargs:
                    fn_scope.add(arg.arg)
                if stmt.args.vararg:
                    fn_scope.add(stmt.args.vararg.arg)
                if stmt.args.kwarg:
                    fn_scope.add(stmt.args.kwarg.arg)
                _check_block_vars(stmt.body, fn_scope)
                continue
            if isinstance(stmt, ast.ClassDef):
                for item in stmt.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _check_block_vars([item], scope)
                continue

            # Check loads in RHS / expressions before adding LHS targets.
            expr_nodes: list[ast.AST] = []
            if isinstance(stmt, ast.Assign):
                expr_nodes.append(stmt.value)
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                expr_nodes.append(stmt.value)
            elif isinstance(stmt, ast.AugAssign):
                expr_nodes.extend([stmt.target, stmt.value])
            elif isinstance(stmt, ast.Return) and stmt.value is not None:
                expr_nodes.append(stmt.value)
            elif isinstance(stmt, ast.Expr):
                expr_nodes.append(stmt.value)
            elif isinstance(stmt, ast.If):
                expr_nodes.append(stmt.test)
            elif isinstance(stmt, ast.While):
                expr_nodes.append(stmt.test)
            elif isinstance(stmt, ast.For):
                expr_nodes.append(stmt.iter)

            for root_expr in expr_nodes:
                comp_vars: set[str] = set()
                for sub in ast.walk(root_expr):
                    if isinstance(sub, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                        for gen in sub.generators:
                            _collect_targets(gen.target, comp_vars)
                for sub in ast.walk(root_expr):
                    if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                        if sub.id not in scope and sub.id not in comp_vars:
                            issues.append(
                                {
                                    "line": sub.lineno,
                                    "category": "Uninitialized Variable",
                                    "severity": "error",
                                    "message": f"Variable `{sub.id}` is referenced before assignment.",
                                    "fix_hint": f"Initialize `{sub.id}` before using it on line {sub.lineno}.",
                                }
                            )

            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    _collect_targets(t, scope)
            elif isinstance(stmt, ast.AnnAssign):
                _collect_targets(stmt.target, scope)
            elif isinstance(stmt, ast.For):
                _collect_targets(stmt.target, scope)
                _check_block_vars(stmt.body, set(scope))
                _check_block_vars(stmt.orelse, set(scope))
            elif isinstance(stmt, ast.While):
                _check_block_vars(stmt.body, set(scope))
                _check_block_vars(stmt.orelse, set(scope))
            elif isinstance(stmt, ast.If):
                _check_block_vars(stmt.body, set(scope))
                _check_block_vars(stmt.orelse, set(scope))

    _check_block_vars(tree.body, set(defined_globals))

    # Check Python literal division/modulo by zero.
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
            and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, (int, float))
            and node.right.value == 0
        ):
            issues.append(
                {
                    "line": node.lineno,
                    "category": "Division by Zero Risk",
                    "severity": "warning",
                    "message": "Division or modulo by `0` will raise `ZeroDivisionError` at runtime.",
                    "fix_hint": "Use a non-zero divisor or guard the division with `if divisor != 0:`.",
                }
            )

    # Deduplicate identical line+message findings.
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[int | None, str]] = set()
    for item in issues:
        key = (item.get("line"), item["message"])
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _check_multilang_semantics(
    source_code: str,
    language: str,
    evidence: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Run static semantic checks for C, C++, Java, JS, TS, Rust, and Go."""
    issues: list[dict[str, Any]] = []
    lines = source_code.splitlines()
    spec_re = re.compile(r"%%|%[-+ 0#]*(?:\d+)?(?:\.\d+)?[hlL]*([diuoxXfFeEgGcsp])")
    uninit_vars: set[str] = set()
    fn_ranges = [
        (int(fn["start_line"]), int(fn["end_line"]))
        for fn in evidence.get("functions", [])
        if fn.get("start_line") and fn.get("end_line")
    ]
    has_classes = any(
        re.match(r"^\s*(?:public\s+|private\s+|abstract\s+)?(?:class|struct)\s+[A-Za-z_]\w*", ln)
        for ln in lines
    )

    def _inside_function_body(line_no: int) -> bool:
        if not fn_ranges:
            return True
        return any(s <= line_no <= e for s, e in fn_ranges)

    # Check unreachable code, scanf &, format-argument count, div-by-zero, and uninit reads.
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*", "#")):
            continue

        if re.match(r"^(?:return\b[^;]*;|break;|continue;)\s*$", stripped):
            if idx < len(lines):
                next_stripped = lines[idx].strip()
                if next_stripped and not next_stripped.startswith(("}", "//", "/*", "case ", "default:")):
                    issues.append(
                        {
                            "line": idx + 1,
                            "category": "Unreachable Code",
                            "severity": "warning",
                            "message": f"Statement on line {idx + 1} appears unreachable after `{stripped}` on line {idx}.",
                            "fix_hint": "Remove unreachable statements after `return`/`break` or move them before the exit statement.",
                        }
                    )

        # Division or modulo by literal zero (`x / 0` or `x % 0`) outside string literals
        code_no_strings = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', stripped)
        if re.search(r"(?<![/<>!=])(?:/|%)\s*0(?![.\d])", code_no_strings) and "/*" not in code_no_strings and "//" not in code_no_strings:
            issues.append(
                {
                    "line": idx,
                    "category": "Division by Zero Risk",
                    "severity": "warning",
                    "message": f"Possible division or modulo by zero on line {idx}.",
                    "fix_hint": "Ensure the divisor is non-zero before dividing or add a guard condition.",
                }
            )

        # C scanf checks: missing `&` on scalar vars + format count mismatch + track input-initialized vars
        scanf_m = re.search(r"\bscanf\s*\((.*)\)\s*;?", stripped)
        if scanf_m:
            sargs = _split_top_level_args(scanf_m.group(1))
            if sargs and sargs[0].startswith('"') and sargs[0].endswith('"'):
                fmt = sargs[0][1:-1]
                specs = [m.group(1) for m in spec_re.finditer(fmt) if m.group(0) != "%%"]
                targets = sargs[1:]
                if len(specs) != len(targets):
                    issues.append(
                        {
                            "line": idx,
                            "category": "Format Specifier Mismatch",
                            "severity": "warning",
                            "message": f"`scanf` format string expects {len(specs)} argument(s), but {len(targets)} target(s) were passed.",
                            "fix_hint": "Match each `%` specifier in `scanf` with one corresponding `&variable` argument.",
                        }
                    )
                for sp, raw_arg in zip(specs, targets):
                    cleaned = raw_arg.strip()
                    vname = cleaned.lstrip("&").strip()
                    uninit_vars.discard(vname)
                    if sp != "s" and not cleaned.startswith("&") and re.fullmatch(r"[A-Za-z_]\w*", cleaned):
                        issues.append(
                            {
                                "line": idx,
                                "category": "Input Pointer Risk",
                                "severity": "warning",
                                "message": f"`scanf` on line {idx} passes `{cleaned}` without `&` for `%{sp}`.",
                                "fix_hint": f"Use `&{cleaned}` so `scanf` receives the memory address of `{cleaned}`.",
                            }
                        )
            continue

        # C++ cin / Go fmt.Scan / Java Scanner also initialize targets
        if re.search(r"\b(?:std::)?cin\s*>>|\bfmt\.Scan(?:ln|f)?\s*\(", stripped):
            for tok in re.findall(r"\b([A-Za-z_]\w*)\b", stripped):
                uninit_vars.discard(tok)
            continue

        # printf format count check + uninitialized var usage check
        printf_m = re.search(r"\b(?:printf|fmt\.Printf)\s*\((.*)\)\s*;?", stripped)
        if printf_m:
            pargs = _split_top_level_args(printf_m.group(1))
            if pargs and pargs[0].startswith('"') and pargs[0].endswith('"'):
                fmt = pargs[0][1:-1]
                specs = [m.group(1) for m in spec_re.finditer(fmt) if m.group(0) != "%%"]
                if "*" not in fmt and len(specs) != len(pargs) - 1:
                    issues.append(
                        {
                            "line": idx,
                            "category": "Format Specifier Mismatch",
                            "severity": "warning",
                            "message": f"`printf` format string has {len(specs)} specifier(s) but {len(pargs) - 1} value argument(s).",
                            "fix_hint": "Pass one argument for each `%` format specifier (or use `%%` for a literal `%`).",
                        }
                    )
            for arg_expr in pargs[1:]:
                for ident in re.findall(r"\b([A-Za-z_]\w*)\b", arg_expr):
                    if ident in uninit_vars:
                        issues.append(
                            {
                                "line": idx,
                                "category": "Uninitialized Variable",
                                "severity": "warning",
                                "message": f"Variable `{ident}` is used in output on line {idx} before being assigned or read.",
                                "fix_hint": f"Initialize `{ident}` or read input into it (e.g. via `scanf`) before using it.",
                            }
                        )
            continue

        # Track uninitialized declarations vs assignments (skip class/struct fields)
        decl_m = _DECL_STMT_RE.match(stripped)
        if decl_m and "(" not in stripped.split("=", 1)[0]:
            if not has_classes or _inside_function_body(idx):
                array_dims = _parse_array_decl_dims(decl_m.group(1))
                for vname, vrhs in _parse_c_style_decl_items(decl_m.group(1)):
                    if vrhs is None:
                        if vname not in array_dims:
                            uninit_vars.add(vname)
                    else:
                        for ident in re.findall(r"\b([A-Za-z_]\w*)\b", vrhs):
                            if ident in uninit_vars:
                                issues.append(
                                    {
                                        "line": idx,
                                        "category": "Uninitialized Variable",
                                        "severity": "warning",
                                        "message": f"Variable `{ident}` is used on line {idx} before being initialized.",
                                        "fix_hint": f"Assign a value to `{ident}` before referencing it.",
                                    }
                                )
                        uninit_vars.discard(vname)
            continue

        assign_m = re.match(r"^\s*([A-Za-z_]\w*)\s*=\s*(.+?)\s*;?\s*$", stripped)
        if assign_m and not stripped.startswith(("if", "else", "while", "for", "return")):
            lhs_var, rhs_expr = assign_m.groups()
            for ident in re.findall(r"\b([A-Za-z_]\w*)\b", rhs_expr):
                if ident in uninit_vars:
                    issues.append(
                        {
                            "line": idx,
                            "category": "Uninitialized Variable",
                            "severity": "warning",
                            "message": f"Variable `{ident}` is read on line {idx} before receiving a value.",
                            "fix_hint": f"Assign `{ident}` or read it from input before using it.",
                        }
                    )
            uninit_vars.discard(lhs_var)

    # Check infinite loop patterns (`while (true)` / `while (1)` / `for (;;)` without break/return).
    for lp in evidence.get("loops", []):
        start_ln = lp["start_line"]
        end_ln = lp["end_line"]
        snippet = lp.get("snippet", "")
        header = lines[start_ln - 1].strip() if 1 <= start_ln <= len(lines) else ""
        if re.search(r"\bwhile\s*\(\s*(?:true|1)\s*\)|\bfor\s*\(\s*;\s*;\s*\)|\bloop\s*\{", header):
            if not re.search(r"\b(break|return)\b", snippet):
                issues.append(
                    {
                        "line": start_ln,
                        "category": "Infinite Loop Risk",
                        "severity": "warning",
                        "message": f"Unbounded loop at line {start_ln} has no visible `break` or `return` exit.",
                        "fix_hint": "Add an explicit loop termination condition or `break` / `return` path.",
                    }
                )

    for trav in evidence.get("linked_list_traversal", []):
        if not trav.get("advances_pointer", True):
            ptr = trav["pointer_variable"]
            attr = trav["next_attribute"]
            issues.append(
                {
                    "line": trav["start_line"],
                    "category": "Infinite Loop Risk",
                    "severity": "warning",
                    "message": f"Linked-list loop at line {trav['start_line']} does not advance `{ptr}` via `{attr}`.",
                    "fix_hint": f"Advance `{ptr}` to `{ptr}->{attr}` or `{ptr}.{attr}` inside the loop body.",
                }
            )

    return issues


def _build_plain_english_summary(language: str, structure: dict[str, Any]) -> str:
    topic = structure.get("detected_topic") or structure.get("topic_classification", "Code")
    fn_names = [f["name"] for f in structure.get("functions", [])]
    loop_count = len(structure.get("loops", []))
    cond_count = len(structure.get("conditions", []))
    parts = [f"Analyzed {language.upper()} submission classified as {topic}."]
    if fn_names:
        parts.append(f"Defines {len(fn_names)} function(s): {', '.join(fn_names[:4])}.")
    if loop_count or cond_count:
        parts.append(f"Contains {loop_count} loop(s) and {cond_count} conditional branch(es).")
    return " ".join(parts)


def run_comprehensive_diagnostics(
    source_code: str,
    language: str = "python",
) -> dict[str, Any]:
    """Perform full static 'What's Right & What's Wrong' diagnostics across 8 languages."""
    lang = language.strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        return {
            "language": lang,
            "is_valid": False,
            "status_label": "Issues Found in Code",
            "whats_right": [],
            "whats_wrong": [
                {
                    "line": None,
                    "category": "Unsupported Language",
                    "severity": "error",
                    "message": f"Unsupported language '{language}'.",
                    "fix_hint": f"Choose one of: {', '.join(SUPPORTED_LANGUAGES)}.",
                }
            ],
            "structure_summary": {
                "plain_english_summary": "Unsupported language requested.",
                "topic_classification": "Invalid",
                "initializations": [],
                "inputs": [],
                "outputs": [],
                "functions": [],
                "conditions": [],
                "loops": [],
            },
        }

    analysis = analyze_source_code(source_code, language=lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        is_syntax = analysis["status"] == "syntax_error"
        line_no = analysis.get("line")
        return {
            "language": lang,
            "is_valid": False,
            "status_label": "Issues Found in Code",
            "whats_right": [],
            "whats_wrong": [
                {
                    "line": line_no,
                    "category": "Syntax Error" if is_syntax else "Validation Guard",
                    "severity": "error",
                    "message": analysis["message"],
                    "fix_hint": (
                        _syntax_fix_hint(analysis["message"], lang)
                        if is_syntax
                        else "Provide non-empty valid source code within 300 lines and 16 KB."
                    ),
                }
            ],
            "structure_summary": {
                "plain_english_summary": (
                    f"Could not parse {lang.upper()} code due to a "
                    f"{'syntax error' if is_syntax else 'validation error'}."
                ),
                "topic_classification": "Parse Error",
                "initializations": [],
                "inputs": [],
                "outputs": [],
                "functions": [],
                "conditions": [],
                "loops": [],
            },
        }

    whats_right: list[str] = [
        f"Valid {lang.upper()} syntax with balanced delimiters and safe static AST/CST bounds."
    ]

    if lang == "python":
        tree: ast.Module = analysis["tree"]
        structure = _extract_python_structure_report(tree, analysis["lines"])
        whats_wrong = _check_python_semantics(tree, analysis["lines"])
    else:
        ev_report = extract_multilang_evidence(source_code, language=lang)
        evidence = ev_report.get("evidence", {})
        structure = _build_multilang_structure_report(source_code, lang, evidence)
        whats_wrong = _check_multilang_semantics(source_code, lang, evidence)

    from app.analyzers.code_optimizer import _detect_topic_signals

    detected_topic, _, _ = _detect_topic_signals(
        source_code,
        lang,
        loops_count=len(structure.get("loops", [])),
        has_recursion=structure.get("topic_classification") == "Recursion",
        has_oop=structure.get("topic_classification") == "OOP & Polymorphism",
        has_linked_list=structure.get("topic_classification") == "Linked List Traversal",
    )
    structure["detected_topic"] = detected_topic

    if structure["functions"]:
        fn_list = ", ".join(f["name"] for f in structure["functions"][:5])
        whats_right.append(f"Defined {len(structure['functions'])} function(s): {fn_list}.")
    if structure["initializations"]:
        whats_right.append(
            f"Declared/initialized variables across {len(structure['initializations'])} statement(s)."
        )
    if structure.get("inputs") or structure.get("outputs"):
        whats_right.append(
            f"Detected {len(structure.get('inputs', []))} input read(s) and {len(structure.get('outputs', []))} output statement(s)."
        )
    if structure["loops"]:
        whats_right.append(f"Detected {len(structure['loops'])} loop construct(s).")
    if structure["conditions"]:
        whats_right.append(f"Detected {len(structure['conditions'])} conditional branch(es).")

    is_valid = len(whats_wrong) == 0
    return {
        "language": lang,
        "is_valid": is_valid,
        "status_label": "Code Passed All Checks" if is_valid else "Issues Found in Code",
        "whats_right": whats_right,
        "whats_wrong": whats_wrong,
        "structure_summary": {
            "plain_english_summary": _build_plain_english_summary(lang, structure),
            **structure,
        },
    }
