import ast
import re
from typing import Any

from app.analyzers.multilang_analyzer import (
    _LOOP_NODE_TYPES,
    SUPPORTED_LANGUAGES,
    analyze_source_code,
    extract_multilang_evidence,
    get_ts_parser,
)
from app.engine.execution_simulator import simulate_code_execution


def _strip_comments_and_strings(text: str, language: str) -> str:
    if language == "python":
        return re.sub(r"#.*|\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", " ", text)
    return re.sub(
        r"//.*|/\*[\s\S]*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`",
        " ",
        text,
    )


def _detect_topic_signals(
    source_code: str,
    language: str,
    *,
    loops_count: int = 0,
    has_recursion: bool = False,
    has_oop: bool = False,
    has_linked_list: bool = False,
) -> tuple[str, float, list[str]]:
    """Classify the primary DSA/programming topic with confidence and matched signals."""
    stripped = _strip_comments_and_strings(source_code, language)
    lowered = stripped.lower()
    signals: list[str] = []

    is_dp = bool(
        re.search(r"\b(?:dp|memo|cache|tab|table)\s*[\[\(]", lowered)
        or re.search(r"@(?:functools\.)?(?:lru_cache|cache)\b", source_code)
        or re.search(r"\bdp\s*=\s*\[", lowered)
    )
    if is_dp:
        signals.append("DP/memoization table or cache")

    is_tree = bool(
        re.search(r"\bTreeNode\b", stripped)
        or (
            re.search(r"(?:\.|->)\s*left\b", stripped)
            and re.search(r"(?:\.|->)\s*right\b", stripped)
        )
        or any(tok in lowered for tok in ("inorder", "preorder", "postorder", "bst"))
    )
    if is_tree:
        signals.append("binary tree left/right structure")

    is_graph = bool(
        any(tok in lowered for tok in ("adj", "adjacency", "dijkstra", "topological", "neighbors"))
        or (
            any(tok in lowered for tok in ("bfs", "dfs"))
            and ("visited" in lowered or "queue" in lowered or "graph" in lowered)
        )
    )
    if is_graph:
        signals.append("graph adjacency/traversal")

    is_queue = bool(
        re.search(r"\b(?:deque|Queue|ArrayDeque|LinkedList)\b", stripped)
        and re.search(r"\b(?:popleft|enqueue|dequeue|offer|poll)\b", lowered)
    ) or ("enqueue" in lowered and "dequeue" in lowered)
    if is_queue:
        signals.append("FIFO queue operations")

    is_stack = bool(
        re.search(r"\bStack\b", stripped)
        or (
            re.search(r"\b(?:push|append)\b", lowered)
            and re.search(r"\bpop\s*\(", lowered)
            and re.search(r"\b(?:peek|top|stack)\b", lowered)
        )
    )
    if is_stack:
        signals.append("LIFO stack operations")

    is_bsearch = bool(
        re.search(r"\bmid\b", lowered)
        and (
            ("low" in lowered and "high" in lowered)
            or ("left" in lowered and "right" in lowered)
        )
        and bool(re.search(r"(?://|/)\s*2\b|>>\s*1\b", stripped))
    )
    if is_bsearch:
        signals.append("midpoint index halving")

    is_sort = bool(
        re.search(r"\b(?:bubble_?sort|merge_?sort|quick_?sort|insertion_?sort|selection_?sort|heap_?sort|sort)\b", lowered)
        and loops_count >= 1
    ) or (
        loops_count >= 2
        and bool(re.search(r"\[\s*\w+\s*\+\s*1\s*\]|\bswap\s*\(", stripped))
    )
    if is_sort:
        signals.append("element comparison/swapping sort")

    is_two_ptr = bool(
        re.search(r"\bwhile\s*\(?\s*(?:left|l|start)\s*<\s*(?:right|r|end)", lowered)
        and re.search(r"\b(?:left|l|start)\s*\+=|\b(?:left|l|start)\+\+", lowered)
        and re.search(r"\b(?:right|r|end)\s*-=|\b(?:right|r|end)--", lowered)
    )
    if is_two_ptr:
        signals.append("converging two-pointer loop")

    is_hashing = bool(
        re.search(r"\b(?:HashMap|HashSet|unordered_map|unordered_set|dict|set|Map|Set)\b", stripped)
        or re.search(r"\{\s*\}", stripped)
    ) and loops_count >= 1
    if is_hashing:
        signals.append("hash map/set lookup")

    is_math = bool(
        any(tok in lowered for tok in ("gcd", "lcm", "is_prime", "isprime", "prime", "factorial"))
        or re.search(r"\bmod\b|%\s*(?:1000000007|10\*\*9|2)\b", lowered)
    )
    if is_math:
        signals.append("numeric/number-theory computation")

    if has_linked_list or (
        re.search(r"\bclass\s+Node\b|\bstruct\s+Node\b", stripped)
        and re.search(r"(?:\.|->)\s*next\b", stripped)
    ):
        signals.append("pointer next-node traversal")
        return "Linked List", 0.96, signals
    if is_tree:
        return "Tree", 0.92, signals
    if is_graph:
        return "Graph", 0.92, signals
    if is_dp:
        return "Dynamic Programming", 0.93, signals
    if is_queue:
        return "Queue", 0.90, signals
    if is_stack:
        return "Stack", 0.90, signals
    if is_bsearch:
        return "Binary Search", 0.94, signals
    if is_sort:
        return "Sorting", 0.90, signals
    if is_two_ptr:
        return "Two Pointers", 0.88, signals
    if has_oop:
        signals.append("class inheritance/override hierarchy")
        return "OOP / Polymorphism", 0.93, signals
    if has_recursion:
        signals.append("self-recursive invocation")
        return "Recursion", 0.92, signals
    if is_hashing:
        return "Arrays & Hashing", 0.86, signals
    if is_math:
        return "Math / Number Theory", 0.84, signals
    if any(tok in lowered for tok in ("substring", "palindrome", "anagram", ".split(", ".join(", "charat", "strlen")):
        signals.append("string/character processing")
        return "Strings", 0.82, signals
    if loops_count > 0:
        signals.append("iterative loop execution")
        return "Control Flow", 0.82, signals
    return "Functions & Expressions", 0.78, ["sequential statements / expressions"]


def _python_loop_and_recursion_metrics(tree: ast.Module) -> dict[str, Any]:
    max_depth = 0
    loops_count = 0
    has_log_loop = False
    has_2d_alloc = False
    has_1d_alloc = False
    has_recursion = False
    max_rec_fanout = 0
    rec_halving = False
    has_memo = False
    has_oop = False
    has_linked_list = False
    class_count = 0

    def _walk_loops(node: ast.AST, depth: int) -> None:
        nonlocal max_depth, loops_count, has_log_loop
        is_loop = isinstance(node, (ast.For, ast.AsyncFor, ast.While))
        next_depth = depth + 1 if is_loop else depth
        if is_loop:
            loops_count += 1
            max_depth = max(max_depth, next_depth)
            if isinstance(node, ast.While):
                cond_src = ast.unparse(node.test)
                if ".next" in cond_src:
                    nonlocal has_linked_list
                    has_linked_list = True
            body_src = ast.unparse(node)
            if re.search(r"(?://=|/=)\s*2\b|\*=\s*2\b|\bmid\s*=", body_src):
                has_log_loop = True
        for child in ast.iter_child_nodes(node):
            _walk_loops(child, next_depth)

    _walk_loops(tree, 0)

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            class_count += 1
            if node.bases:
                has_oop = True
        elif isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                dec_src = ast.unparse(dec)
                if "cache" in dec_src or "lru_cache" in dec_src:
                    has_memo = True
            self_calls = 0
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                    if sub.func.id == node.name:
                        self_calls += 1
                        call_src = ast.unparse(sub)
                        if "// 2" in call_src or "/ 2" in call_src or "mid" in call_src:
                            rec_halving = True
                elif isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name):
                    if sub.value.id.lower() in {"memo", "cache", "dp"}:
                        has_memo = True
            if self_calls > 0:
                has_recursion = True
                max_rec_fanout = max(max_rec_fanout, self_calls)
        elif isinstance(node, (ast.List, ast.ListComp, ast.Dict, ast.DictComp, ast.Set, ast.SetComp)):
            node_src = ast.unparse(node)
            if isinstance(node, ast.ListComp) and re.search(r"\bfor\b.*\bfor\b", node_src):
                has_2d_alloc = True
            elif isinstance(node, ast.List) and node.elts and isinstance(node.elts[0], ast.List):
                has_2d_alloc = True
            else:
                has_1d_alloc = True

    if class_count >= 2:
        has_oop = True

    return {
        "max_loop_depth": max_depth,
        "loops_count": loops_count,
        "has_log_loop": has_log_loop,
        "has_2d_alloc": has_2d_alloc,
        "has_1d_alloc": has_1d_alloc,
        "has_recursion": has_recursion,
        "max_rec_fanout": max_rec_fanout,
        "rec_halving": rec_halving,
        "has_memo": has_memo,
        "has_oop": has_oop,
        "has_linked_list": has_linked_list,
    }


def _cst_loop_and_recursion_metrics(source_code: str, language: str) -> dict[str, Any]:
    report = extract_multilang_evidence(source_code, language=language)
    evidence = report.get("evidence", {}) if report.get("status") == "ok" else {}
    funcs = evidence.get("functions", [])
    loops = evidence.get("loops", [])
    traversals = evidence.get("linked_list_traversal", [])
    lines = source_code.splitlines()

    max_depth = 0
    if report.get("status") == "ok":
        parser = get_ts_parser(language)
        tree = parser.parse(source_code.encode("utf-8"))

        def _walk_cst(node: Any, depth: int) -> None:
            nonlocal max_depth
            next_d = depth + 1 if node.type in _LOOP_NODE_TYPES else depth
            max_depth = max(max_depth, next_d)
            for child in node.children:
                _walk_cst(child, next_d)

        _walk_cst(tree.root_node, 0)

    max_rec_fanout = 0
    rec_halving = False
    for fn in funcs:
        s_ln = int(fn["start_line"])
        e_ln = int(fn["end_line"])
        full_fn = "\n".join(lines[s_ln - 1 : e_ln])
        body = full_fn.split("{", 1)[1] if "{" in full_fn else full_fn
        clean_body = _strip_comments_and_strings(body, language)
        calls = re.findall(
            rf"(?<![.\w])(?:(?:this|self)\.)?{re.escape(str(fn['name']))}\s*\(",
            clean_body,
        )
        if calls:
            max_rec_fanout = max(max_rec_fanout, len(calls))
            if re.search(rf"{re.escape(str(fn['name']))}\s*\([^)]*(?:/\s*2|>>\s*1|\bmid\b)", clean_body):
                rec_halving = True

    stripped = _strip_comments_and_strings(source_code, language)
    lowered = stripped.lower()
    has_log_loop = bool(re.search(r"/=\s*2\b|\*=\s*2\b|>>=\s*1\b|\bmid\s*=", lowered)) and len(loops) > 0
    has_2d_alloc = bool(re.search(r"\[\s*[^\]]+\s*\]\s*\[\s*[^\]]+\s*\]|vector\s*<\s*vector\s*<", stripped))
    has_1d_alloc = bool(
        re.search(r"\bnew\s+\w+\s*\[|\b(?:vector|ArrayList|HashMap|HashSet|Vec|map|make\s*\(|let\s+\w+\s*=\s*\[)", stripped)
    )
    has_memo = bool(re.search(r"\b(?:memo|cache|dp)\s*\[", lowered))
    class_decls = re.findall(
        r"^\s*(?:public\s+|private\s+|abstract\s+)?(?:class|interface|struct)\s+[A-Za-z_]\w*",
        source_code,
        flags=re.MULTILINE,
    )
    has_oop = bool(
        re.search(r"\b(?:extends|implements)\b|@Override\b|\boverride\b", source_code)
        or (len(class_decls) >= 2 and any(f.get("class_name") for f in funcs))
    )

    return {
        "max_loop_depth": max_depth,
        "loops_count": len(loops),
        "has_log_loop": has_log_loop,
        "has_2d_alloc": has_2d_alloc,
        "has_1d_alloc": has_1d_alloc,
        "has_recursion": max_rec_fanout > 0,
        "max_rec_fanout": max_rec_fanout,
        "rec_halving": rec_halving,
        "has_memo": has_memo,
        "has_oop": has_oop,
        "has_linked_list": len(traversals) > 0,
    }


def _estimate_complexity(metrics: dict[str, Any], detected_topic: str) -> dict[str, str]:
    max_depth = int(metrics["max_loop_depth"])
    fanout = int(metrics["max_rec_fanout"])
    has_rec = bool(metrics["has_recursion"])
    has_memo = bool(metrics["has_memo"])
    has_log = bool(metrics["has_log_loop"])
    rec_halving = bool(metrics["rec_halving"])
    has_2d = bool(metrics["has_2d_alloc"])
    has_1d = bool(metrics["has_1d_alloc"])

    # Time complexity static estimate
    if has_rec and fanout >= 2 and not has_memo and not rec_halving:
        time_o = "O(2^n)"
        time_reason = f"Static AST/CST estimate: branching recursion makes {fanout} unmemoized self-calls per step."
    elif has_rec and fanout >= 2 and rec_halving:
        time_o = "O(n log n)"
        time_reason = "Static AST/CST estimate: divide-and-conquer recursion halves input while combining subproblems."
    elif (detected_topic == "Binary Search" or has_log or (has_rec and rec_halving)) and max_depth <= 1:
        time_o = "O(log n)"
        time_reason = "Static AST/CST estimate: search space halves on each iteration or recursive step."
    elif max_depth >= 3:
        time_o = f"O(n^{max_depth})"
        time_reason = f"Static AST/CST estimate: detected {max_depth} nested loop levels."
    elif max_depth == 2:
        time_o = "O(n^2)"
        time_reason = "Static AST/CST estimate: detected 2 nested loop levels iterating over input size."
    elif max_depth == 1 or has_rec:
        time_o = "O(n)"
        time_reason = (
            "Static AST/CST estimate: single-pass loop traversal."
            if max_depth == 1
            else "Static AST/CST estimate: linear recursive call chain."
        )
    else:
        time_o = "O(1)"
        time_reason = "Static AST/CST estimate: constant number of statements with no loops or recursion."

    # Space complexity static estimate
    if has_2d:
        space_o = "O(n^2)"
        space_reason = "Allocates a 2D matrix/table in memory."
    elif has_rec and rec_halving and max_depth == 0:
        space_o = "O(log n)"
        space_reason = "Uses logarithmic call-stack frames."
    elif has_rec or has_1d or has_memo:
        space_o = "O(n)"
        space_reason = (
            "Uses recursion stack depth proportional to input."
            if has_rec and not has_1d
            else "Allocates linear auxiliary container or DP table."
        )
    else:
        space_o = "O(1)"
        space_reason = "Uses only fixed scalar variables/pointers."

    return {
        "time": time_o,
        "space": space_o,
        "reason": f"{time_reason} {space_reason}",
    }


def _try_python_optimizations(source_code: str, tree: ast.Module) -> dict[str, Any] | None:
    """Apply deterministic, AST-verified optimizations for Python code."""
    lines = source_code.splitlines()

    # 1. Naive branching recursion (e.g., fib(n - 1) + fib(n - 2)) -> O(n) time / O(1) space DP
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and len(node.args.args) == 1:
            param = node.args.args[0].arg
            fn_name = node.name
            fn_src = ast.get_source_segment(source_code, node) or ""
            double_fib = re.search(
                rf"\breturn\s+{re.escape(fn_name)}\s*\(\s*{re.escape(param)}\s*-\s*1\s*\)\s*\+\s*{re.escape(fn_name)}\s*\(\s*{re.escape(param)}\s*-\s*2\s*\)",
                fn_src,
            )
            if double_fib:
                start = node.lineno
                end = node.end_lineno or start
                indent = " " * (len(lines[start - 1]) - len(lines[start - 1].lstrip()))
                new_fn = [
                    f"{indent}def {fn_name}({param}):",
                    f"{indent}    if {param} <= 1:",
                    f"{indent}        return {param}",
                    f"{indent}    prev_val, curr_val = 0, 1",
                    f"{indent}    for _ in range(2, {param} + 1):",
                    f"{indent}        prev_val, curr_val = curr_val, prev_val + curr_val",
                    f"{indent}    return curr_val",
                ]
                optimized = "\n".join(lines[: start - 1] + new_fn + lines[end:])
                return {
                    "title": f"Replace Exponential Recursion `{fn_name}` with Bottom-Up Iterative DP",
                    "optimized_code": optimized,
                    "time": "O(n)",
                    "space": "O(1)",
                    "explanation": (
                        f"Avoids recomputing overlapping `{fn_name}({param} - 1)` and `{fn_name}({param} - 2)` subtrees "
                        "by iterating once with two rolling state variables, reducing time from O(2^n) to O(n) and auxiliary space to O(1)."
                    ),
                }

    # 2. Nested `for i in range(len(arr)): for j in range(i + 1, len(arr)):` returning True/pairs on target sum
    m_twosum = re.search(
        r"def\s+(\w+)\s*\(\s*(\w+)\s*,\s*(\w+)\s*\):\s*\n"
        r"(?:\s+for\s+(\w+)\s+in\s+range\(len\(\2\)\):\s*\n"
        r"\s+for\s+(\w+)\s+in\s+range\(\4\s*\+\s*1\s*,\s*len\(\2\)\):\s*\n"
        r"\s+if\s+\2\[\4\]\s*\+\s*\2\[\5\]\s*==\s*\3:\s*\n"
        r"\s+return\s+(?:\(\4,\s*\5\)|\[\4,\s*\5\]|True).*?\n"
        r"(?:\s+return\s+(?:None|\(\)|\[\]|False))?)",
        source_code,
        flags=re.DOTALL,
    )
    if m_twosum:
        fn_name, arr_var, tgt_var = m_twosum.group(1), m_twosum.group(2), m_twosum.group(3)
        ret_line = m_twosum.group(0)
        returns_bool = "True" in ret_line
        ret_hit = "True" if returns_bool else "(seen[need], idx)" if "(" in ret_line else "[seen[need], idx]"
        ret_miss = "False" if returns_bool else "None"
        optimized = re.sub(
            re.escape(m_twosum.group(0)),
            (
                f"def {fn_name}({arr_var}, {tgt_var}):\n"
                f"    seen = {{}}\n"
                f"    for idx, val in enumerate({arr_var}):\n"
                f"        need = {tgt_var} - val\n"
                f"        if need in seen:\n"
                f"            return {ret_hit}\n"
                f"        seen[val] = idx\n"
                f"    return {ret_miss}"
            ),
            source_code,
            count=1,
        )
        return {
            "title": "Single-Pass Hash Lookup Replacing Nested O(n^2) Scan",
            "optimized_code": optimized,
            "time": "O(n)",
            "space": "O(n)",
            "explanation": (
                f"Replaces the nested index pair scan on `{arr_var}` with an O(1) dictionary complement lookup (`{tgt_var} - val`), "
                "reducing time complexity from O(n^2) to O(n)."
            ),
        }

    # 3. Redundant `if <cond>: return True / else: return False`
    m_bool_ret = re.search(
        r"(^[ \t]*)if\s+(.+?):\s*\n\1[ \t]+return\s+True\s*\n\1else:\s*\n\1[ \t]+return\s+False",
        source_code,
        flags=re.MULTILINE,
    )
    if m_bool_ret:
        ind, cond_txt = m_bool_ret.group(1), m_bool_ret.group(2).strip()
        optimized = source_code.replace(m_bool_ret.group(0), f"{ind}return bool({cond_txt})", 1)
        return {
            "title": "Simplify Redundant Boolean Return Branch",
            "optimized_code": optimized,
            "time": "O(1)",
            "space": "O(1)",
            "explanation": f"Returns `bool({cond_txt})` directly instead of branching solely to return `True` or `False`.",
        }

    return None


def _try_multilang_optimizations(source_code: str, language: str) -> dict[str, Any] | None:
    """Apply deterministic CST-verified optimizations for C, C++, Java, JS, TS, Rust, and Go."""
    # 1. Binary branching Fibonacci recursion -> iterative DP
    m_fib = re.search(
        r"\b(fib\w*)\s*\([^)]*\b(\w+)\b[^)]*\)\s*\{[^}]*\breturn\s+\1\s*\(\s*\2\s*-\s*1\s*\)\s*\+\s*\1\s*\(\s*\2\s*-\s*2\s*\)\s*;",
        source_code,
        flags=re.DOTALL,
    )
    if m_fib and language in {"c", "cpp", "java", "javascript", "typescript"}:
        fn_name, param = m_fib.group(1), m_fib.group(2)
        if language in {"c", "cpp", "java"}:
            replacement_body = (
                f"{{\n"
                f"    if ({param} <= 1) return {param};\n"
                f"    int prev = 0, curr = 1;\n"
                f"    for (int i = 2; i <= {param}; i++) {{\n"
                f"        int next = prev + curr;\n"
                f"        prev = curr;\n"
                f"        curr = next;\n"
                f"    }}\n"
                f"    return curr;\n"
                f"}}"
            )
        else:
            replacement_body = (
                f"{{\n"
                f"    if ({param} <= 1) return {param};\n"
                f"    let prev = 0, curr = 1;\n"
                f"    for (let i = 2; i <= {param}; i++) {{\n"
                f"        const next = prev + curr;\n"
                f"        prev = curr;\n"
                f"        curr = next;\n"
                f"    }}\n"
                f"    return curr;\n"
                f"}}"
            )
        brace_open = source_code.find("{", m_fib.start())
        depth = 0
        brace_close = -1
        for pos in range(brace_open, len(source_code)):
            if source_code[pos] == "{":
                depth += 1
            elif source_code[pos] == "}":
                depth -= 1
                if depth == 0:
                    brace_close = pos
                    break
        if brace_close > brace_open:
            optimized = source_code[:brace_open] + replacement_body + source_code[brace_close + 1 :]
            return {
                "title": f"Replace Exponential Recursion `{fn_name}` with Bottom-Up Iterative DP",
                "optimized_code": optimized,
                "time": "O(n)",
                "space": "O(1)",
                "explanation": (
                    f"Replaces overlapping recursive `{fn_name}({param} - 1) + {fn_name}({param} - 2)` calls with an O(n) "
                    "rolling loop in O(1) auxiliary space."
                ),
            }

    # 2. Redundant `if (cond) { return true; } else { return false; }`
    m_bool = re.search(
        r"if\s*\(([^)\n]+)\)\s*\{\s*return\s+true;\s*\}\s*else\s*\{\s*return\s+false;\s*\}",
        source_code,
    )
    if m_bool and language in {"c", "cpp", "java", "javascript", "typescript", "go", "rust"}:
        cond_txt = m_bool.group(1).strip()
        optimized = source_code.replace(m_bool.group(0), f"return ({cond_txt});", 1)
        return {
            "title": "Simplify Redundant Boolean Branch",
            "optimized_code": optimized,
            "time": "O(1)",
            "space": "O(1)",
            "explanation": f"Returns the evaluated boolean expression `({cond_txt})` directly.",
        }

    return None


def analyze_topic_complexity_and_optimization(
    source_code: str,
    language: str = "python",
    stdin_input: str = "",
) -> dict[str, Any]:
    """Statically detect topic/DSA pattern, estimate Big-O complexity, and suggest verified optimizations."""
    lang = language.strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        return {
            "detected_topic": "Unsupported Language",
            "topic_confidence": 0.0,
            "topic_signals": [],
            "original_complexity": {
                "time": "N/A",
                "space": "N/A",
                "reason": f"Language '{language}' is not supported.",
            },
            "optimized_suggestion": {
                "available": False,
                "title": "No optimization available",
                "optimized_code": "",
                "time": "N/A",
                "space": "N/A",
                "explanation": "Select one of the 8 supported languages.",
                "output_verified": False,
                "verification_note": "Not parsed",
            },
        }

    analysis = analyze_source_code(source_code, language=lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        return {
            "detected_topic": "Syntax Error",
            "topic_confidence": 0.0,
            "topic_signals": [],
            "original_complexity": {
                "time": "N/A",
                "space": "N/A",
                "reason": "Fix syntax or validation errors to estimate Big-O complexity.",
            },
            "optimized_suggestion": {
                "available": False,
                "title": "No optimization available",
                "optimized_code": "",
                "time": "N/A",
                "space": "N/A",
                "explanation": "Fix syntax errors before requesting optimization suggestions.",
                "output_verified": False,
                "verification_note": "Not parsed",
            },
        }

    if lang == "python":
        metrics = _python_loop_and_recursion_metrics(analysis["tree"])
    else:
        metrics = _cst_loop_and_recursion_metrics(source_code, lang)

    detected_topic, topic_conf, signals = _detect_topic_signals(
        source_code,
        lang,
        loops_count=metrics["loops_count"],
        has_recursion=metrics["has_recursion"],
        has_oop=metrics["has_oop"],
        has_linked_list=metrics["has_linked_list"],
    )
    orig_complexity = _estimate_complexity(metrics, detected_topic)

    candidate = (
        _try_python_optimizations(source_code, analysis["tree"])
        if lang == "python"
        else _try_multilang_optimizations(source_code, lang)
    )

    if candidate is not None:
        opt_code = candidate["optimized_code"]
        reparse = analyze_source_code(opt_code, language=lang)
        if reparse["status"] == "ok":
            output_verified = False
            verification_note = "Static Parse Verified"
            keep_candidate = True
            if lang == "python":
                orig_sim = simulate_code_execution(source_code, language="python", stdin_input=stdin_input)
                opt_sim = simulate_code_execution(opt_code, language="python", stdin_input=stdin_input)
                if (
                    orig_sim.get("status") == "ok"
                    and opt_sim.get("status") == "ok"
                    and not orig_sim.get("needs_input")
                    and not orig_sim.get("truncated")
                    and not opt_sim.get("truncated")
                ):
                    if orig_sim.get("final_output") == opt_sim.get("final_output"):
                        output_verified = True
                        verification_note = "Output Verified (matched bounded trace stdout)"
                    else:
                        keep_candidate = False
            if keep_candidate:
                return {
                    "detected_topic": detected_topic,
                    "topic_confidence": topic_conf,
                    "topic_signals": signals,
                    "original_complexity": orig_complexity,
                    "optimized_suggestion": {
                        "available": True,
                        "title": candidate["title"],
                        "optimized_code": opt_code,
                        "time": candidate["time"],
                        "space": candidate["space"],
                        "explanation": candidate["explanation"],
                        "output_verified": output_verified,
                        "verification_note": verification_note,
                    },
                }

    return {
        "detected_topic": detected_topic,
        "topic_confidence": topic_conf,
        "topic_signals": signals,
        "original_complexity": orig_complexity,
        "optimized_suggestion": {
            "available": False,
            "title": "No asymptotic change suggested",
            "optimized_code": "",
            "time": orig_complexity["time"],
            "space": orig_complexity["space"],
            "explanation": "Already well-structured — no major asymptotic speedup detected.",
            "output_verified": False,
            "verification_note": "Static Parse Verified",
        },
    }
