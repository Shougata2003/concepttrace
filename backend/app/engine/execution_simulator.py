import ast
import re
from typing import Any, Final

from app.analyzers.multilang_analyzer import analyze_source_code, extract_multilang_evidence

MAX_SIMULATION_STEPS: Final[int] = 250
MAX_INTERNAL_OPS: Final[int] = 2500
MAX_SIM_CALL_DEPTH: Final[int] = 25
MAX_RECURSION_TRACE_DEPTH: Final[int] = 12
SIMULATION_SUPPORTED_LANGUAGES: Final[frozenset[str]] = frozenset({"python"})

_LANG_DISPLAY_NAMES: Final[dict[str, str]] = {
    "python": "Python",
    "c": "C",
    "cpp": "C++",
    "java": "Java",
    "javascript": "JavaScript",
    "rust": "Rust",
    "go": "Go",
    "typescript": "TypeScript",
}

_PROCESS_META: Final[dict[str, tuple[str, str]]] = {
    "PREPROCESSOR": ("Library / Import", "purple"),
    "DECLARE": ("Declare Variables", "blue"),
    "INPUT_READ": ("Read Input (stdin)", "cyan"),
    "FUNCTION_DEF": ("Function Def", "purple"),
    "FUNCTION_CALL": ("Function Call", "purple"),
    "CONDITION_TRUE": ("Condition -> True", "amber"),
    "CONDITION_FALSE": ("Condition -> False", "red"),
    "LOOP_ITERATION": ("Loop Iteration", "cyan"),
    "VARIABLE_ASSIGN": ("Variable Assign", "blue"),
    "POINTER_ADVANCE": ("Pointer Advance", "emerald"),
    "DP_TRANSITION": ("DP State Transition", "cyan"),
    "DS_UPDATE": ("Data Structure Update", "emerald"),
    "CONSOLE_OUTPUT": ("Console Output", "green"),
    "RETURN": ("Return", "pink"),
    "STEP_ERROR": ("Error / Hint", "red"),
}

_STD_HEADER_NOTES: Final[dict[str, str]] = {
    "stdio.h": "stdio.h provides standard input/output functions such as printf and scanf.",
    "stdlib.h": "stdlib.h provides memory allocation (malloc/free) and conversion utilities.",
    "string.h": "string.h provides string manipulation helpers like strlen and strcpy.",
    "math.h": "math.h provides mathematical functions like sqrt and pow.",
    "iostream": "iostream provides standard C++ stream I/O (std::cout and std::cin).",
    "vector": "vector provides the dynamic std::vector container.",
    "string": "string provides the std::string class.",
    "fmt": "fmt provides formatted I/O functions such as fmt.Println and fmt.Scan.",
}


class _SimulationLimitReached(Exception):
    pass


class _ReturnSignal(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


class _SimStaticError(ValueError):
    """Structured beginner-friendly runtime/static error raised during tracing."""

    def __init__(self, title: str, message: str, fix_hint: str, line: int | None = None) -> None:
        super().__init__(message)
        self.title = title
        self.message = message
        self.fix_hint = fix_hint
        self.line = line

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": "error",
            "title": self.title,
            "message": self.message.replace("`", ""),
            "fix_hint": self.fix_hint.replace("`", ""),
        }


class _SimUnsupportedError(_SimStaticError):
    """Raised when a Python construct is outside bounded static AST execution."""


class _MissingValue:
    """Sentinel representing an uninitialized or input-pending variable value."""

    def __init__(self, vars_needed: tuple[str, ...], reason: str = "awaiting_input") -> None:
        self.vars_needed = tuple(dict.fromkeys(vars_needed))
        self.reason = reason

    def combine(self, other: "_MissingValue") -> "_MissingValue":
        reason = (
            "awaiting_input"
            if self.reason == "awaiting_input" or other.reason == "awaiting_input"
            else "uninitialized"
        )
        return _MissingValue(self.vars_needed + other.vars_needed, reason=reason)

    def placeholder_text(self) -> str:
        joined = ", ".join(self.vars_needed)
        if self.reason == "awaiting_input":
            return f"<needs input for {joined}>"
        return f"<uninitialized: {joined}>"

    def __str__(self) -> str:
        return self.placeholder_text()

    def __repr__(self) -> str:
        return self.placeholder_text()


class _CstObjectRef:
    """Simulated OOP object instance across Java, C++, JS, and TypeScript."""

    def __init__(
        self,
        declared_class: str,
        runtime_class: str,
        fields: dict[str, Any] | None = None,
    ) -> None:
        self.declared_class = declared_class
        self.runtime_class = runtime_class
        self.fields: dict[str, Any] = dict(fields or {})

    def descriptor(self) -> str:
        if self.declared_class and self.declared_class != self.runtime_class and self.declared_class not in {"var", "let", "const", "auto"}:
            return f"{self.runtime_class} instance (ref: {self.declared_class})"
        return f"{self.runtime_class} instance"

    def __str__(self) -> str:
        return self.descriptor()

    def __repr__(self) -> str:
        return self.descriptor()


class _SimInstance:
    """Lightweight simulated Python object instance (e.g. Node)."""

    def __init__(self, class_name: str, obj_id: int) -> None:
        self.class_name = class_name
        self.obj_id = obj_id
        self.attrs: dict[str, Any] = {}

    def format_short(self) -> str:
        if "data" in self.attrs:
            return f"{self.class_name}({self.attrs['data']!r})"
        if "val" in self.attrs:
            return f"{self.class_name}({self.attrs['val']!r})"
        if "value" in self.attrs:
            return f"{self.class_name}({self.attrs['value']!r})"
        return f"{self.class_name}#{self.obj_id}"


class _SimClass:
    def __init__(self, name: str, methods: dict[str, ast.FunctionDef]) -> None:
        self.name = name
        self.methods = methods


class _SimFunction:
    def __init__(self, node: ast.FunctionDef, closure_env: dict[str, Any]) -> None:
        self.node = node
        self.closure_env = closure_env


def _format_display_value(val: Any, *, for_var: bool = False) -> str:
    """Format any simulated value cleanly without leaking internal Python object reprs."""
    if isinstance(val, _MissingValue):
        return val.reason if for_var else val.placeholder_text()
    if isinstance(val, _CstObjectRef):
        return val.descriptor()
    if isinstance(val, _SimInstance):
        return val.format_short()
    if isinstance(val, _SimClass):
        return f"<class {val.name}>"
    if isinstance(val, _SimFunction):
        return f"<fn {val.node.name}>"
    if isinstance(val, bool):
        return ("true" if val else "false") if for_var else str(val)
    if isinstance(val, (int, float)):
        return str(val)
    if val is None:
        return "None"
    if isinstance(val, list):
        return "[" + ", ".join(_format_display_value(v, for_var=for_var) for v in val[:16]) + ("]" if len(val) <= 16 else ", ...]")
    if isinstance(val, tuple):
        return "(" + ", ".join(_format_display_value(v, for_var=for_var) for v in val[:16]) + ")"
    if isinstance(val, str):
        return repr(val) if for_var else val
    return str(val)


def _format_value(val: Any) -> str:
    if isinstance(val, _MissingValue):
        return val.reason
    if isinstance(val, _CstObjectRef):
        return val.descriptor()
    if isinstance(val, _SimInstance):
        return val.format_short()
    if isinstance(val, _SimClass):
        return f"<class {val.name}>"
    if isinstance(val, _SimFunction):
        return f"<fn {val.node.name}>"
    if isinstance(val, list):
        return "[" + ", ".join(_format_value(v) for v in val[:16]) + ("]" if len(val) <= 16 else ", ...]")
    if isinstance(val, tuple):
        return "(" + ", ".join(_format_value(v) for v in val[:16]) + ")"
    return repr(val)


def _derive_timeline_fields(
    *,
    process_type: str,
    flow_phase: str,
    flow_badge: str,
    changed_variables: list[str] | None = None,
    jump_summary: str = "",
    whats_happening: str = "",
    condition_expression: str | None = None,
    timeline_tag: str | None = None,
    timeline_detail: str | None = None,
) -> tuple[str, str]:
    """Return short 1-2 word `timeline_tag` and concise `timeline_detail` for timeline tiles."""
    tag = timeline_tag
    if not tag:
        badge = (flow_badge or "").upper()
        if badge == "NEW OBJ":
            tag = "New Obj"
        elif badge == "OVERRIDE":
            tag = "Override"
        elif badge == "END" or flow_phase == "TERMINATE":
            tag = "End"
        elif badge == "ERR" or process_type == "STEP_ERROR":
            tag = "Error"
        elif process_type == "DECLARE":
            tag = "Declare"
        elif process_type == "INPUT_READ":
            tag = "Input"
        elif process_type == "CONSOLE_OUTPUT":
            tag = "Print"
        elif process_type == "CONDITION_TRUE":
            tag = "Cond T"
        elif process_type == "CONDITION_FALSE":
            tag = "Cond F"
        elif flow_phase == "LOOP_BACK":
            tag = "Loop Back"
        elif process_type == "POINTER_ADVANCE":
            tag = "Advance"
        elif process_type == "DP_TRANSITION":
            tag = "DP State"
        elif process_type == "DS_UPDATE":
            tag = "DS Update"
        elif process_type == "RETURN" or flow_phase == "RETURN":
            tag = "Return"
        elif process_type == "FUNCTION_CALL" or flow_phase in {"FUNCTION_CALL", "RECURSIVE_CALL"}:
            tag = "Call"
        elif process_type == "FUNCTION_DEF" or flow_phase == "INITIALIZE":
            tag = "Init"
        else:
            tag = "Assign"

    detail = (timeline_detail or "").strip()
    if not detail:
        if tag == "Print":
            detail = "prints output"
        elif tag in {"Cond T", "Cond F"} and condition_expression:
            detail = condition_expression
        elif tag == "End":
            detail = "program exits"
        elif changed_variables:
            detail = whats_happening or f"updated {', '.join(changed_variables[:2])}"
        else:
            detail = whats_happening or jump_summary or tag
    detail = detail.replace("`", "")
    if len(detail) > 36:
        detail = detail[:33].rstrip() + "..."
    return tag, detail


def _unescape_literal(raw: str) -> str:
    """Decode common escape sequences in a quoted literal safely without eval."""
    out: list[str] = []
    i = 0
    n = len(raw)
    escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\", "0": "\0"}
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n and raw[i + 1] in escapes:
            out.append(escapes[raw[i + 1]])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_top_level_args(arg_str: str) -> list[str]:
    """Split comma-separated call arguments respecting quotes and nested parens."""
    args: list[str] = []
    current: list[str] = []
    depth = 0
    quote: str | None = None
    escaped = False
    for ch in arg_str:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        if ch == "\\" and quote is not None:
            current.append(ch)
            escaped = True
            continue
        if ch in ('"', "'", "`"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            current.append(ch)
            continue
        if quote is None:
            if ch in ("(", "[", "{"):
                depth += 1
            elif ch in (")", "]", "}"):
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                piece = "".join(current).strip()
                if piece:
                    args.append(piece)
                current = []
                continue
        current.append(ch)
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


# Safe recursive-descent expression tokenizer/evaluator for non-Python CST code.
_EXPR_TOKEN_RE: Final[re.Pattern[str]] = re.compile(
    r"""
    \s*(
        "(?:\\.|[^"\\])*"
        | '(?:\\.|[^'\\])*'
        | `(?:\\.|[^`\\])*`
        | === | !== | == | != | <= | >= | && | \|\| | //
        | \d+\.\d+ | \d+
        | [A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*
        | [+\-*/%()\[\]<>!,]
    )
    """,
    re.VERBOSE,
)


class _SafeExprEvaluator:
    """Zero-eval recursive-descent evaluator for C/C++/Java/JS/TS/Rust/Go expressions."""

    def __init__(
        self,
        env: dict[str, Any],
        uninit_vars: set[str],
        awaiting_vars: set[str],
        integer_div: bool = True,
    ) -> None:
        self.env = env
        self.uninit_vars = uninit_vars
        self.awaiting_vars = awaiting_vars
        self.integer_div = integer_div
        self.tokens: list[str] = []
        self.pos = 0

    def eval(self, expr: str) -> Any:
        text = expr.strip().rstrip(";").strip()
        if not text:
            return ""

        # Template literal `hello ${var}`
        if text.startswith("`") and text.endswith("`") and text.count("`") == 2:
            inner = text[1:-1]

            def _sub_tpl(match: re.Match[str]) -> str:
                val = self.eval(match.group(1))
                return val.placeholder_text() if isinstance(val, _MissingValue) else str(val)

            return re.sub(r"\$\{([^}]+)\}", _sub_tpl, inner)

        self.tokens = _EXPR_TOKEN_RE.findall(text)
        self.pos = 0
        if not self.tokens:
            return text
        val = self._parse_or()
        return val

    def _peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _consume(self) -> str:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def _parse_or(self) -> Any:
        left = self._parse_and()
        while self._peek() in {"||", "or"}:
            self._consume()
            right = self._parse_and()
            if isinstance(left, _MissingValue):
                return left
            if isinstance(right, _MissingValue):
                return right
            left = bool(left) or bool(right)
        return left

    def _parse_and(self) -> Any:
        left = self._parse_cmp()
        while self._peek() in {"&&", "and"}:
            self._consume()
            right = self._parse_cmp()
            if isinstance(left, _MissingValue):
                return left
            if isinstance(right, _MissingValue):
                return right
            left = bool(left) and bool(right)
        return left

    def _parse_cmp(self) -> Any:
        left = self._parse_add()
        while self._peek() in {"==", "===", "!=", "!==", "<", "<=", ">", ">="}:
            op = self._consume()
            right = self._parse_add()
            missing = _combine_missing(left, right)
            if missing is not None:
                left = missing
                continue
            try:
                if op in {"==", "==="}:
                    left = left == right
                elif op in {"!=", "!=="}:
                    left = left != right
                elif op == "<":
                    left = left < right
                elif op == "<=":
                    left = left <= right
                elif op == ">":
                    left = left > right
                elif op == ">=":
                    left = left >= right
            except TypeError:
                left = False
        return left

    def _parse_add(self) -> Any:
        left = self._parse_mul()
        while self._peek() in {"+", "-"}:
            op = self._consume()
            right = self._parse_mul()
            missing = _combine_missing(left, right)
            if missing is not None:
                left = missing
                continue
            if op == "+":
                if isinstance(left, str) or isinstance(right, str):
                    left = f"{'' if left is None else left}{'' if right is None else right}"
                elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
                    left = left + right
                else:
                    left = f"{left}{right}"
            else:
                if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                    left = left - right
        return left

    def _parse_mul(self) -> Any:
        left = self._parse_unary()
        while self._peek() in {"*", "/", "//", "%"}:
            op = self._consume()
            right = self._parse_unary()
            missing = _combine_missing(left, right)
            if missing is not None:
                left = missing
                continue
            if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                if op == "*":
                    left = left * right
                elif op in {"/", "//"}:
                    if right == 0:
                        raise _SimStaticError(
                            "Division by Zero",
                            "Expression divides by 0, which is undefined at runtime.",
                            "Ensure the denominator is non-zero before dividing.",
                        )
                    if op == "//" or (self.integer_div and isinstance(left, int) and isinstance(right, int)):
                        left = int(left / right)
                    else:
                        left = left / right
                elif op == "%":
                    if right == 0:
                        raise _SimStaticError(
                            "Modulo by Zero",
                            "Modulo operation `% 0` divides by zero, which is undefined.",
                            "Check that the divisor is greater than zero.",
                        )
                    left = left % right
        return left

    def _parse_unary(self) -> Any:
        tok = self._peek()
        if tok in {"-", "+", "!", "not"}:
            self._consume()
            val = self._parse_unary()
            if isinstance(val, _MissingValue):
                return val
            if tok == "-" and isinstance(val, (int, float)):
                return -val
            if tok == "+" and isinstance(val, (int, float)):
                return +val
            if tok in {"!", "not"}:
                return not bool(val)
            return val
        return self._parse_primary()

    def _parse_primary(self) -> Any:
        tok = self._peek()
        if tok is None:
            return ""
        if tok == "(":
            self._consume()
            # Handle simple C/Java cast like (double)a or (int)x
            if (
                self._peek() in {"int", "float", "double", "long", "char"}
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1] == ")"
            ):
                cast_type = self._consume()
                self._consume()  # ')'
                val = self._parse_unary()
                if isinstance(val, _MissingValue):
                    return val
                if cast_type == "int":
                    return int(float(val))
                if cast_type in {"float", "double"}:
                    return float(val)
                return val
            val = self._parse_or()
            if self._peek() == ")":
                self._consume()
            return val

        if tok == "[":
            self._consume()
            items: list[Any] = []
            while self._peek() is not None and self._peek() != "]":
                items.append(self._parse_or())
                if self._peek() == ",":
                    self._consume()
                else:
                    break
            if self._peek() == "]":
                self._consume()
            return self._parse_postfix("list", items)

        if tok == "sizeof" and self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1] == "(":
            self._consume()  # sizeof
            self._consume()  # (
            type_sizes = {
                "char": 1,
                "short": 2,
                "int": 4,
                "float": 4,
                "long": 8,
                "double": 8,
                "size_t": 8,
            }
            if self._peek() in type_sizes and self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1] in {")", "*"}:
                tname = self._consume()
                if self._peek() == "*":
                    self._consume()
                if self._peek() == ")":
                    self._consume()
                return type_sizes[tname]
            inner_val = self._parse_or()
            if self._peek() == ")":
                self._consume()
            if isinstance(inner_val, _MissingValue):
                return inner_val
            if isinstance(inner_val, list):
                return max(0, len(inner_val)) * 4
            if isinstance(inner_val, str):
                return len(inner_val)
            return 4

        if tok == "len" and self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1] == "(":
            self._consume()  # len
            self._consume()  # (
            inner_val = self._parse_or()
            if self._peek() == ")":
                self._consume()
            if isinstance(inner_val, _MissingValue):
                return inner_val
            if isinstance(inner_val, (list, tuple, str, dict)):
                return len(inner_val)
            raise _SimStaticError(
                "Invalid len() Argument",
                f"Cannot compute `len()` on `{_format_display_value(inner_val)}`.",
                "Pass a list, array, slice, or string to `len()`.",
            )

        self._consume()
        if (tok.startswith('"') and tok.endswith('"')) or (tok.startswith("'") and tok.endswith("'")):
            inner = _unescape_literal(tok[1:-1])
            return self._parse_postfix("str", inner)
        if re.fullmatch(r"\d+", tok):
            return int(tok)
        if re.fullmatch(r"\d+\.\d+", tok):
            return float(tok)
        if tok in {"true", "True"}:
            return True
        if tok in {"false", "False"}:
            return False
        if tok in {"null", "NULL", "nullptr", "nil", "None"}:
            return None
        if "." in tok:
            if tok in {"Arrays.toString", "Arrays.deepToString"} and self._peek() == "(":
                self._consume()  # '('
                arg_val = self._parse_or() if self._peek() != ")" else []
                if self._peek() == ")":
                    self._consume()
                if isinstance(arg_val, _MissingValue):
                    return arg_val
                return _format_display_value(arg_val, for_var=True)
            if tok == "String.valueOf" and self._peek() == "(":
                self._consume()
                arg_val = self._parse_or() if self._peek() != ")" else ""
                if self._peek() == ")":
                    self._consume()
                if isinstance(arg_val, _MissingValue):
                    return arg_val
                return _format_display_value(arg_val)
            if tok in {"Math.max", "Math.min", "Math.abs", "Integer.parseInt", "Double.parseDouble"} and self._peek() == "(":
                self._consume()
                m_args: list[Any] = []
                while self._peek() is not None and self._peek() != ")":
                    m_args.append(self._parse_or())
                    if self._peek() == ",":
                        self._consume()
                    else:
                        break
                if self._peek() == ")":
                    self._consume()
                if any(isinstance(a, _MissingValue) for a in m_args):
                    return next(a for a in m_args if isinstance(a, _MissingValue))
                if tok == "Math.max" and m_args:
                    return max(m_args)
                if tok == "Math.min" and m_args:
                    return min(m_args)
                if tok == "Math.abs" and m_args and isinstance(m_args[0], (int, float)):
                    return abs(m_args[0])
                if tok == "Integer.parseInt" and m_args:
                    return int(str(m_args[0]).strip())
                if tok == "Double.parseDouble" and m_args:
                    return float(str(m_args[0]).strip())
                return 0
            parts = tok.split(".")
            cur_obj: Any = self.env.get(parts[0])
            for attr in parts[1:]:
                if isinstance(cur_obj, (list, tuple, str)) and attr in {"length", "len", "size"}:
                    if self._peek() == "(" and self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1] == ")":
                        self._consume()
                        self._consume()
                    cur_obj = len(cur_obj)
                    continue
                if isinstance(cur_obj, (list, tuple)) and attr == "join" and self._peek() == "(":
                    self._consume()  # '('
                    sep_val = ","
                    if self._peek() != ")":
                        sep_raw = self._parse_or()
                        if isinstance(sep_raw, _MissingValue):
                            return sep_raw
                        sep_val = str(sep_raw)
                    if self._peek() == ")":
                        self._consume()
                    cur_obj = sep_val.join(_format_display_value(x) for x in cur_obj)
                    continue
                if isinstance(cur_obj, _CstObjectRef):
                    cur_obj = cur_obj.fields.get(attr, _MissingValue((tok,), reason="uninitialized"))
                elif isinstance(cur_obj, _SimInstance):
                    cur_obj = cur_obj.attrs.get(attr, _MissingValue((tok,), reason="uninitialized"))
                elif isinstance(cur_obj, dict):
                    cur_obj = cur_obj.get(attr, _MissingValue((tok,), reason="uninitialized"))
                else:
                    return _MissingValue((tok,), reason="uninitialized")
            return self._parse_postfix(tok, cur_obj)
        if tok in self.awaiting_vars:
            return self._parse_postfix(tok, _MissingValue((tok,), reason="awaiting_input"))
        if tok in self.uninit_vars:
            return self._parse_postfix(tok, _MissingValue((tok,), reason="uninitialized"))
        if tok in self.env:
            return self._parse_postfix(tok, self.env[tok])
        return self._parse_postfix(tok, _MissingValue((tok,), reason="uninitialized"))

    def _parse_postfix(self, base_name: str, val: Any) -> Any:
        while self._peek() == "[":
            self._consume()  # '['
            idx = self._parse_or()
            if self._peek() == "]":
                self._consume()
            if isinstance(val, _MissingValue):
                return val
            if isinstance(idx, _MissingValue):
                return idx
            if not isinstance(val, (list, tuple, str, dict)):
                raise _SimStaticError(
                    "Invalid Index Target",
                    f"Cannot index `{base_name}` because it holds `{_format_display_value(val)}`.",
                    f"Ensure `{base_name}` is an array, list, or indexable collection.",
                )
            if isinstance(val, dict):
                val = val.get(idx, _MissingValue((f"{base_name}[{idx}]",), reason="uninitialized"))
                continue
            if not isinstance(idx, int) or idx < 0 or idx >= len(val):
                raise _SimStaticError(
                    "Index Out of Bounds",
                    f"Index `{idx}` is out of bounds for `{base_name}` (length {len(val)}).",
                    f"Keep index `{idx}` within `0` to `{max(0, len(val) - 1)}`.",
                )
            val = val[idx]
        return val


def _ensure_initialized_value(val: Any) -> None:
    """Prevent internal uninitialized sentinels from leaking into stdout."""
    if isinstance(val, _MissingValue) and val.reason == "uninitialized":
        names = ", ".join(val.vars_needed) or "value"
        raise _SimStaticError(
            "Uninitialized Variable Read",
            f"Variable `{names}` is read before being initialized.",
            f"Assign a value to `{names}` before using or printing it.",
        )


def _combine_missing(left: Any, right: Any) -> _MissingValue | None:
    if isinstance(left, _MissingValue) and isinstance(right, _MissingValue):
        return left.combine(right)
    if isinstance(left, _MissingValue):
        return left
    if isinstance(right, _MissingValue):
        return right
    return None


def _format_c_specifier(spec: str, val: Any) -> str:
    """Format a single value against a C/Go printf specifier safely."""
    _ensure_initialized_value(val)
    if isinstance(val, _MissingValue):
        return val.placeholder_text()
    conv = spec[-1]
    if conv in {"d", "i", "u"}:
        if isinstance(val, bool):
            return "1" if val else "0"
        if isinstance(val, (int, float)):
            return str(int(val))
        return str(val)
    if conv in {"f", "F"}:
        prec_match = re.search(r"\.(\d+)", spec)
        prec = int(prec_match.group(1)) if prec_match else 6
        if isinstance(val, (int, float)):
            return f"{float(val):.{prec}f}"
        return str(val)
    if conv == "c":
        if isinstance(val, int) and 0 <= val <= 127:
            return chr(val)
        text = str(val)
        return text[0] if text else ""
    if conv == "s":
        return str(val)
    if conv in {"x", "X"} and isinstance(val, int):
        return format(val, conv)
    return str(val)


def _format_printf_string(
    fmt_text: str,
    arg_exprs: list[str],
    evaluator: _SafeExprEvaluator,
) -> tuple[str, list[_MissingValue]]:
    """Substitute %d, %f, %s, %c, %% specifiers with safely evaluated expressions."""
    out: list[str] = []
    missing_refs: list[_MissingValue] = []
    arg_idx = 0
    i = 0
    n = len(fmt_text)
    spec_re = re.compile(r"%[-+ 0#]*(?:\d+)?(?:\.\d+)?[hlL]*[diuoxXfFeEgGcsp%]")

    while i < n:
        if fmt_text[i] != "%":
            out.append(fmt_text[i])
            i += 1
            continue
        m = spec_re.match(fmt_text, i)
        if not m:
            out.append("%")
            i += 1
            continue
        spec = m.group(0)
        i = m.end()
        if spec == "%%":
            out.append("%")
            continue
        if arg_idx < len(arg_exprs):
            val = evaluator.eval(arg_exprs[arg_idx])
            arg_idx += 1
            if isinstance(val, _MissingValue):
                missing_refs.append(val)
            out.append(_format_c_specifier(spec, val))
        else:
            out.append(spec)

    return "".join(out), missing_refs


def _extract_multilang_print(
    line: str,
    evaluator: _SafeExprEvaluator,
) -> tuple[str | None, list[_MissingValue]]:
    """Extract formatted console output and any missing inputs for non-Python prints."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("//", "/*", "*")):
        return None, []

    # C printf(...) or Go fmt.Printf(...) / fmt.Print(...)
    m = re.search(r"\b(?:printf|fmt\.(Printf|Print))\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(2))
        if not args:
            return None, []
        is_fmt_print = m.group(1) == "Print"
        if is_fmt_print:
            missing: list[_MissingValue] = []
            pieces: list[str] = []
            for a in args:
                val = evaluator.eval(a)
                _ensure_initialized_value(val)
                if isinstance(val, _MissingValue):
                    missing.append(val)
                    pieces.append(val.placeholder_text())
                else:
                    pieces.append(_format_display_value(val))
            return "".join(pieces), missing

        first_val = evaluator.eval(args[0])
        _ensure_initialized_value(first_val)
        fmt_str = first_val.placeholder_text() if isinstance(first_val, _MissingValue) else str(first_val)
        if len(args) > 1 or "%" in fmt_str:
            return _format_printf_string(fmt_str, args[1:], evaluator)
        return fmt_str, ([first_val] if isinstance(first_val, _MissingValue) else [])

    # C puts(...)
    m = re.search(r"\bputs\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        val = evaluator.eval(args[0]) if args else ""
        _ensure_initialized_value(val)
        text = val.placeholder_text() if isinstance(val, _MissingValue) else _format_display_value(val)
        return f"{text}\n", ([val] if isinstance(val, _MissingValue) else [])

    # C++ std::cout << ...
    if re.search(r"\b(?:std::)?cout\s*<<", stripped):
        rhs = re.split(r"\b(?:std::)?cout\s*<<", stripped, maxsplit=1)[1].rstrip(";").strip()
        chunks = [c.strip() for c in rhs.split("<<") if c.strip()]
        out_parts: list[str] = []
        missing: list[_MissingValue] = []
        for chunk in chunks:
            if chunk in {"endl", "std::endl"}:
                out_parts.append("\n")
            else:
                val = evaluator.eval(chunk)
                _ensure_initialized_value(val)
                if isinstance(val, _MissingValue):
                    missing.append(val)
                    out_parts.append(val.placeholder_text())
                else:
                    out_parts.append(_format_display_value(val))
        return "".join(out_parts), missing

    # Java System.out.println / print
    m = re.search(r"\bSystem\.out\.(println|print)\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        is_ln = m.group(1) == "println"
        args = _split_top_level_args(m.group(2))
        if not args:
            return ("\n" if is_ln else ""), []
        val = evaluator.eval(args[0])
        _ensure_initialized_value(val)
        text = val.placeholder_text() if isinstance(val, _MissingValue) else _format_display_value(val)
        return (f"{text}\n" if is_ln else text), ([val] if isinstance(val, _MissingValue) else [])

    # JS / TS console.log(...)
    m = re.search(r"\bconsole\.log\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        missing: list[_MissingValue] = []
        pieces: list[str] = []
        for a in args:
            val = evaluator.eval(a)
            _ensure_initialized_value(val)
            if isinstance(val, _MissingValue):
                missing.append(val)
                pieces.append(val.placeholder_text())
            else:
                pieces.append(_format_display_value(val))
        return f"{' '.join(pieces)}\n", missing

    # Rust println!(...) / print!(...)
    m = re.search(r"\b(println|print)!\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        is_ln = m.group(1) == "println"
        args = _split_top_level_args(m.group(2))
        if not args:
            return ("\n" if is_ln else ""), []
        first_val = evaluator.eval(args[0])
        _ensure_initialized_value(first_val)
        fmt_val = first_val.placeholder_text() if isinstance(first_val, _MissingValue) else _format_display_value(first_val)
        missing: list[_MissingValue] = [first_val] if isinstance(first_val, _MissingValue) else []
        if len(args) > 1 and "{" in fmt_val:
            idx = 1

            def _sub_rust(_match: re.Match[str]) -> str:
                nonlocal idx
                if idx < len(args):
                    val = evaluator.eval(args[idx])
                    idx += 1
                    _ensure_initialized_value(val)
                    if isinstance(val, _MissingValue):
                        missing.append(val)
                        return val.placeholder_text()
                    return _format_display_value(val)
                return _match.group(0)

            fmt_val = re.sub(r"\{[^}]*\}", _sub_rust, fmt_val)
        return (f"{fmt_val}\n" if is_ln else fmt_val), missing

    # Go fmt.Println(...)
    m = re.search(r"\bfmt\.Println\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        missing: list[_MissingValue] = []
        pieces: list[str] = []
        for a in args:
            val = evaluator.eval(a)
            _ensure_initialized_value(val)
            if isinstance(val, _MissingValue):
                missing.append(val)
                pieces.append(val.placeholder_text())
            else:
                pieces.append(_format_display_value(val))
        return f"{' '.join(pieces)}\n", missing

    return None, []


def _parse_typed_stdin_token(raw_tok: str, expected_type: str, var_name: str) -> tuple[Any, _SimStaticError | None]:
    """Convert a stdin token into int/float/char/str or return a beginner step_error."""
    if expected_type == "int":
        try:
            return int(raw_tok), None
        except ValueError:
            return raw_tok, _SimStaticError(
                "Invalid Integer Input",
                f"Expected a whole number for `{var_name}`, but received `{raw_tok}`.",
                f"Provide an integer (for example `5`) for `{var_name}` in Program Input (stdin).",
            )
    if expected_type == "float":
        try:
            return float(raw_tok), None
        except ValueError:
            return raw_tok, _SimStaticError(
                "Invalid Decimal Input",
                f"Expected a number for `{var_name}`, but received `{raw_tok}`.",
                f"Provide a numeric value (for example `3.14`) for `{var_name}` in Program Input.",
            )
    if expected_type == "char":
        return (raw_tok[0] if raw_tok else ""), None
    return raw_tok, None


def _specifier_to_type(spec: str) -> str:
    conv = spec.strip()[-1] if spec else "s"
    if conv in {"d", "i", "u"}:
        return "int"
    if conv in {"f", "F", "e", "E", "g", "G"}:
        return "float"
    if conv == "c":
        return "char"
    return "str"


def _extract_python_structure_report(tree: ast.Module, lines: list[str]) -> dict[str, Any]:
    """Extract declarations, initializations, I/O, functions, loops, conditions, and topic."""
    initializations: list[dict[str, Any]] = []
    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    functions: list[dict[str, Any]] = []
    loops: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []

    has_linked_list = False
    has_recursion = False
    has_oop = False
    has_binary_search = False
    has_sort = False
    class_count = 0

    def _snippet(lineno: int) -> str:
        return lines[lineno - 1].strip() if 1 <= lineno <= len(lines) else ""

    def _visit_struct(node: ast.AST, enclosing_class: str | None = None) -> None:
        nonlocal has_linked_list, has_recursion, has_oop, has_binary_search, has_sort, class_count
        next_class = enclosing_class
        if isinstance(node, ast.ClassDef):
            class_count += 1
            if node.bases:
                has_oop = True
            next_class = node.name
        elif isinstance(node, ast.FunctionDef):
            params = [arg.arg for arg in node.args.args]
            qualified = f"{enclosing_class}.{node.name}" if enclosing_class else node.name
            functions.append(
                {
                    "name": qualified,
                    "parameters": params,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                }
            )
            sub_stack: list[ast.AST] = list(node.body)
            while sub_stack:
                sub = sub_stack.pop()
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Name) and sub.func.id == node.name:
                        has_recursion = True
                    elif (
                        isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == node.name
                        and isinstance(sub.func.value, ast.Name)
                        and sub.func.value.id in {"self", "cls"}
                    ):
                        has_recursion = True
                sub_stack.extend(ast.iter_child_nodes(sub))
            if "search" in node.name.lower():
                has_binary_search = True
            if "sort" in node.name.lower():
                has_sort = True
        elif isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if targets:
                initializations.append(
                    {
                        "line": node.lineno,
                        "variables": targets,
                        "status": "initialized",
                        "snippet": _snippet(node.lineno),
                    }
                )
                if any(isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "input" for sub in ast.walk(node.value)):
                    inputs.append(
                        {
                            "line": node.lineno,
                            "kind": "input",
                            "variables": targets,
                            "snippet": _snippet(node.lineno),
                        }
                    )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "print":
                outputs.append(
                    {
                        "line": node.lineno,
                        "kind": "print",
                        "snippet": _snippet(node.lineno),
                    }
                )
        elif isinstance(node, ast.While):
            cond_str = ast.unparse(node.test)
            loops.append(
                {
                    "loop_type": "while",
                    "condition": cond_str,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                }
            )
            if ".next" in cond_str:
                has_linked_list = True
            if "mid" in _snippet(node.lineno) or ("low" in cond_str and "high" in cond_str):
                has_binary_search = True
        elif isinstance(node, ast.For):
            target_str = ast.unparse(node.target)
            iter_str = ast.unparse(node.iter)
            loops.append(
                {
                    "loop_type": "for",
                    "condition": f"{target_str} in {iter_str}",
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                }
            )
        elif isinstance(node, ast.If):
            conditions.append(
                {
                    "expression": ast.unparse(node.test),
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                }
            )

        for child in ast.iter_child_nodes(node):
            _visit_struct(child, next_class)

    _visit_struct(tree)
    if class_count >= 2:
        has_oop = True

    if has_linked_list:
        topic = "Linked List Traversal"
    elif has_recursion:
        topic = "Recursion"
    elif has_oop:
        topic = "OOP & Polymorphism"
    elif has_binary_search or has_sort or len(loops) >= 2:
        topic = "Searching / Sorting"
    elif loops or conditions:
        topic = "Iterative Control Flow"
    elif (inputs or outputs) and not functions:
        topic = "Input / Output"
    else:
        topic = "Functions & Expressions"

    initializations.sort(key=lambda item: item["line"])
    inputs.sort(key=lambda item: item["line"])
    outputs.sort(key=lambda item: item["line"])
    functions.sort(key=lambda item: item["start_line"])
    loops.sort(key=lambda item: item["start_line"])
    conditions.sort(key=lambda item: item["start_line"])

    return {
        "topic_classification": topic,
        "initializations": initializations,
        "inputs": inputs,
        "outputs": outputs,
        "functions": functions,
        "loops": loops,
        "conditions": conditions,
    }


def _parse_c_style_decl_items(decl_body: str) -> list[tuple[str, str | None]]:
    """Parse `a, b`, `a = 1, b = 2`, or array declarations like `arr[] = {5, 3}`."""
    items: list[tuple[str, str | None]] = []
    for part in _split_top_level_args(decl_body):
        if "=" in part:
            lhs, rhs = part.split("=", 1)
            lhs_clean = re.sub(r"\s*:\s*[^=]+$", "", lhs.strip())
            lhs_clean = re.sub(r"(\s*\[[^\]]*\])+$", "", lhs_clean.strip()).lstrip("*").strip()
            if re.fullmatch(r"[A-Za-z_]\w*", lhs_clean):
                items.append((lhs_clean, rhs.strip()))
        else:
            var_name = re.sub(r"\s*:\s*[^=]+$", "", part.strip()).lstrip("*").strip()
            var_match = re.match(r"^([A-Za-z_]\w*)(?:\s*\[[^\]]*\])*$", var_name)
            if var_match:
                items.append((var_match.group(1), None))
    return items


def _parse_array_decl_dims(decl_body: str) -> dict[str, list[str]]:
    """Extract declared fixed array dimensions (`int arr[5];` -> {'arr': ['5']})."""
    dims: dict[str, list[str]] = {}
    for part in _split_top_level_args(decl_body):
        if "=" in part:
            continue
        cleaned = part.strip().lstrip("*").strip()
        m = re.match(r"^([A-Za-z_]\w*)((?:\s*\[[^\]]+\])+)$", cleaned)
        if m:
            raw_dims = re.findall(r"\[([^\]]+)\]", m.group(2))
            if raw_dims:
                dims[m.group(1)] = [d.strip() for d in raw_dims]
    return dims


_DECL_STMT_RE: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:const\s+|static\s+|unsigned\s+|signed\s+|let(?:\s+mut)?\s+|var\s+)?(?:(?:std::)?vector\s*<[^>]+>|(?:int|long|short|float|double|char|bool|boolean|size_t|String|string|number|any|auto)(?:\s*\[\s*\])*|let(?:\s+mut)?|var|const)\s+(.+?)\s*;?\s*$"
)


def _build_multilang_structure_report(
    source_code: str,
    language: str,
    evidence: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Build code_structure_report for non-Python Tree-sitter submissions."""
    lines = source_code.splitlines()
    funcs = evidence.get("functions", [])
    loops = evidence.get("loops", [])
    traversals = evidence.get("linked_list_traversal", [])

    initializations: list[dict[str, Any]] = []
    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []

    fn_header_lines = {f["start_line"] for f in funcs}
    assign_re = re.compile(
        r"^\s*(?:struct\s+\w+\*?|Node\*?)?\s*([A-Za-z_]\w*)\s*(?::=|=)\s*(.+?)\s*;?\s*$"
    )
    cond_re = re.compile(r"^\s*(?:else\s+)?if\s*\((.+)\)|^\s*(?:else\s+)?if\s+(.+?)\s*\{")

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*", "#")):
            continue

        # Detect I/O calls cleanly
        scanf_m = re.search(r"\bscanf\s*\((.*)\)\s*;?", stripped)
        if scanf_m:
            sargs = _split_top_level_args(scanf_m.group(1))
            svars = [a.lstrip("&").strip() for a in sargs[1:]]
            inputs.append({"line": idx, "kind": "scanf", "variables": svars, "snippet": stripped})
        elif re.search(r"\b(?:std::)?cin\s*>>", stripped):
            cin_vars = [v.strip() for v in re.split(r">>", re.split(r"\bcin\s*>>", stripped, maxsplit=1)[1].rstrip(";")) if v.strip()]
            inputs.append({"line": idx, "kind": "cin", "variables": cin_vars, "snippet": stripped})
        elif re.search(r"\bfmt\.Scan(?:ln|f)?\s*\(", stripped):
            gm = re.search(r"\bfmt\.Scan(?:ln|f)?\s*\((.*)\)", stripped)
            gvars = [a.lstrip("&").strip() for a in _split_top_level_args(gm.group(1))] if gm else []
            inputs.append({"line": idx, "kind": "fmt.Scan", "variables": gvars, "snippet": stripped})
        elif re.search(r"\.\s*next(?:Int|Double|Float|Line)?\s*\(", stripped):
            jvars = re.findall(r"([A-Za-z_]\w*)\s*=", stripped)
            inputs.append({"line": idx, "kind": "Scanner", "variables": jvars, "snippet": stripped})

        if re.search(r"\b(?:printf|puts|(?:std::)?cout\s*<<|System\.out\.print(?:ln)?|console\.log|println!|print!|fmt\.Print(?:ln|f)?)\b", stripped):
            outputs.append({"line": idx, "kind": "output", "snippet": stripped})

        # Declarations / field & object initializations (`int a, b;`, `Employee emp = new PermanentEmployee();`)
        if idx not in fn_header_lines and not stripped.startswith(("if", "else", "while", "for", "return", "switch", "case")):
            oop_decl_m = re.match(
                r"^\s*(?:(?:public|private|protected|final|static)\s+)*([A-Za-z_]\w*(?:\s*\*)*)\s+([A-Za-z_]\w*)\s*=\s*new\s+([A-Za-z_]\w*)\s*\((.*)\)\s*;?\s*$",
                stripped,
            )
            if oop_decl_m:
                initializations.append(
                    {
                        "line": idx,
                        "variables": [oop_decl_m.group(2)],
                        "status": f"new {oop_decl_m.group(3)}()",
                        "snippet": stripped,
                    }
                )
                continue

            decl_m = _DECL_STMT_RE.match(stripped)
            if decl_m and "(" not in stripped.split("=", 1)[0]:
                decl_items = _parse_c_style_decl_items(decl_m.group(1))
                if decl_items:
                    all_names = [name for name, _ in decl_items]
                    has_any_val = any(val is not None for _, val in decl_items)
                    initializations.append(
                        {
                            "line": idx,
                            "variables": all_names,
                            "status": "initialized" if has_any_val else "declared (uninitialized)",
                            "snippet": stripped,
                        }
                    )
                    continue

            im = assign_re.match(stripped)
            if im:
                initializations.append(
                    {
                        "line": idx,
                        "variables": [im.group(1)],
                        "status": "initialized",
                        "snippet": stripped,
                    }
                )

        cm = cond_re.match(stripped)
        if cm:
            expr = (cm.group(1) or cm.group(2) or "").strip()
            conditions.append({"expression": expr, "start_line": idx, "end_line": idx})

    def _is_true_self_recursion(fn_item: dict[str, Any]) -> bool:
        fn_name = str(fn_item["name"])
        s_ln = int(fn_item["start_line"])
        e_ln = int(fn_item["end_line"])
        if e_ln <= s_ln:
            return False
        full_fn_text = "\n".join(lines[s_ln - 1 : e_ln])
        if "{" in full_fn_text:
            body_text = full_fn_text.split("{", 1)[1]
        elif "=>" in full_fn_text:
            body_text = full_fn_text.split("=>", 1)[1]
        else:
            body_text = "\n".join(lines[s_ln:e_ln])
        # Strip line/block comments and strings so prose never triggers recursion.
        body_clean = re.sub(r"//.*|/\*[\s\S]*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", " ", body_text)
        # Match bare `fn(` or `this.fn(` / `self.fn(`, explicitly excluding `super.fn(`.
        return bool(
            re.search(
                rf"(?<![.\w])(?:(?:this|self)\.)?{re.escape(fn_name)}\s*\(",
                body_clean,
            )
        )

    lowered = source_code.lower()
    has_recursion = any(_is_true_self_recursion(f) for f in funcs)
    class_decls = re.findall(
        r"^\s*(?:public\s+|private\s+|abstract\s+)?(?:class|interface|struct)\s+([A-Za-z_]\w*)",
        source_code,
        flags=re.MULTILINE,
    )
    has_oop = bool(
        re.search(r"\b(?:extends|implements)\b|@Override\b|\boverride\b|\bclass\s+\w+\s*:\s*(?:public|private|protected)\b", source_code)
        or (len(class_decls) >= 2 and any(f.get("class_name") for f in funcs))
    )

    if traversals:
        topic = "Linked List Traversal"
    elif has_recursion:
        topic = "Recursion"
    elif has_oop:
        topic = "OOP & Polymorphism"
    elif "binary" in lowered or ("low" in lowered and "high" in lowered and "mid" in lowered) or "sort" in lowered or len(loops) >= 2:
        topic = "Searching / Sorting"
    elif loops or conditions:
        topic = "Iterative Control Flow"
    elif inputs or ((outputs) and not funcs):
        topic = "Input / Output"
    else:
        topic = "Functions & Expressions"

    return {
        "topic_classification": topic,
        "initializations": initializations,
        "inputs": inputs,
        "outputs": outputs,
        "functions": [
            {
                "name": f.get("qualified_name") or f["name"],
                "parameters": [],
                "start_line": f["start_line"],
                "end_line": f["end_line"],
            }
            for f in funcs
        ],
        "loops": [
            {
                "loop_type": lp["loop_type"],
                "condition": lines[lp["start_line"] - 1].strip() if 1 <= lp["start_line"] <= len(lines) else "",
                "start_line": lp["start_line"],
                "end_line": lp["end_line"],
            }
            for lp in loops
        ],
        "conditions": conditions,
    }


def _derive_control_flow_role(step: dict[str, Any]) -> str:
    ptype = str(step.get("process_type") or "")
    phase = str(step.get("flow_phase") or "")
    detail = f"{step.get('timeline_detail', '')} {step.get('whats_happening', '')}".lower()
    if ptype == "DP_TRANSITION" or re.search(r"\b(?:dp|memo|cache|table)\s*\[", detail):
        return "DP STATE TRANSITION"
    if ptype in {"DS_UPDATE", "POINTER_ADVANCE"}:
        return "DATA STRUCTURE UPDATE"
    if phase == "TERMINATE":
        return "PROGRAM END"
    if ptype == "RETURN" or phase == "RETURN":
        return "RETURN"
    if ptype == "FUNCTION_CALL" or phase in {"FUNCTION_CALL", "RECURSIVE_CALL"}:
        return "FUNCTION CALL"
    if ptype in {"CONDITION_TRUE", "CONDITION_FALSE"} or phase == "CONDITION_EVAL":
        return "CONDITION CHECK"
    if ptype == "LOOP_ITERATION" or phase == "LOOP_BACK":
        return "LOOP ITERATION"
    if ptype == "CONSOLE_OUTPUT":
        return "CONSOLE OUTPUT"
    if ptype == "INPUT_READ":
        return "INPUT READ"
    if ptype == "STEP_ERROR":
        return "ERROR CHECK"
    if ptype == "FUNCTION_DEF":
        return "FUNCTION REGISTERED"
    if ptype == "PREPROCESSOR":
        return "IMPORT / INCLUDE"
    if ptype == "DECLARE":
        return "DECLARATION"
    return "STATE UPDATE"


_OUTPUT_STMT_HINT_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:printf|puts|(?:std::)?cout\s*<<|System\.out\.print(?:ln)?|console\.log|println!|print!|fmt\.Print(?:ln|f)?)\b"
)


def _format_import_telemetry(raw_line: str, language: str) -> tuple[str, str, str]:
    """Return (frame_label, whats_happening, beginner_note) for any language import/include."""
    stripped = raw_line.strip()
    if stripped.startswith("#"):
        inc_m = re.search(r"([<\"][^>\"]+[>\"])", stripped)
        if inc_m:
            target = inc_m.group(1)
            lib_key = target[1:-1]
            note = _STD_HEADER_NOTES.get(
                lib_key,
                f"Includes declarations from `{target}` for this program.",
            )
            return f"Include: {target}", f"Including {target}", note
        clean = stripped.lstrip("#").strip()
        return f"Preprocessor: {clean}", f"Directive `{clean}`", f"Applies preprocessor directive `{stripped}`."

    if language in {"java", "javascript", "typescript", "go"}:
        pkg_m = re.match(r"^package\s+([^;{\s]+)", stripped)
        if pkg_m:
            pkg = pkg_m.group(1).strip('"')
            return (
                f"Package: {pkg}",
                f"Declaring package `{pkg}`",
                f"Declares the `{pkg}` package scope for this file.",
            )
        imp_body = re.sub(r"^import\s+", "", stripped).rstrip(";").strip()
        quoted_m = re.search(r"[\"']([^\"']+)[\"']", imp_body)
        if language == "go" and quoted_m:
            mod = quoted_m.group(1)
            note = _STD_HEADER_NOTES.get(mod, f"Imports package `{mod}` for use in this program.")
            return f"Import: {mod}", f"Importing `{mod}`", note
        mod_name = quoted_m.group(1) if quoted_m else imp_body
        return (
            f"Import: {mod_name}",
            f"Importing `{mod_name}`",
            f"Makes `{mod_name}` classes and helpers available to this program.",
        )

    if language == "rust":
        use_target = re.sub(r"^use\s+", "", stripped).rstrip(";").strip()
        return (
            f"Use: {use_target}",
            f"Bringing `{use_target}` into scope",
            f"Imports symbols from `{use_target}` into the current scope.",
        )

    clean_line = stripped.rstrip(";").strip()
    return f"Import: {clean_line}", f"Loading `{clean_line}`", f"Makes declarations from `{clean_line}` available."


def _finalize_next_lines(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Populate `next_line_number` and explicit `control_flow_role` on every step."""
    for idx, step in enumerate(steps):
        step["next_line_number"] = steps[idx + 1]["line_number"] if idx + 1 < len(steps) else None
        step["control_flow_role"] = _derive_control_flow_role(step)
    return steps


def _derive_default_call_frames(
    call_stack: list[str],
    loop_state: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build indented call_frames metadata for non-recursive / standard execution traces."""
    meaningful = [f for f in call_stack if f not in {"<module>", "<program>"}]
    frames: list[dict[str, Any]] = []
    if meaningful:
        for i, label in enumerate(meaningful):
            is_last = i == len(meaningful) - 1 and loop_state is None
            frames.append(
                {
                    "depth": i,
                    "label": label,
                    "state": "active" if is_last else "waiting",
                }
            )
    else:
        frames.append(
            {
                "depth": 0,
                "label": call_stack[0] if call_stack else "main()",
                "state": "waiting" if loop_state is not None else "active",
            }
        )

    if loop_state is not None:
        it_num = loop_state.get("iteration", 1)
        cond = loop_state.get("condition", "loop")
        frames.append(
            {
                "depth": len(frames),
                "label": f"loop iter {it_num}: {cond}",
                "state": "active",
            }
        )
    return frames


def _parse_func_params(header_line: str, language: str) -> list[str]:
    """Extract parameter names from a C/C++/Java/JS/TS/Rust/Go function header."""
    m = re.search(r"\(([^)]*)\)", header_line)
    if not m:
        return []
    raw_params = m.group(1).strip()
    if not raw_params or raw_params == "void":
        return []
    names: list[str] = []
    for part in _split_top_level_args(raw_params):
        cleaned = part.strip()
        if not cleaned:
            continue
        if language == "rust" and ":" in cleaned:
            lhs = cleaned.split(":", 1)[0].strip()
            ident = re.findall(r"[A-Za-z_]\w*", lhs)
            if ident:
                names.append(ident[-1])
        elif language == "typescript" and ":" in cleaned:
            lhs = cleaned.split(":", 1)[0].strip()
            ident = re.findall(r"[A-Za-z_]\w*", lhs)
            if ident:
                names.append(ident[-1])
        elif language == "go":
            tokens = re.findall(r"[A-Za-z_]\w*", cleaned)
            if tokens:
                names.append(tokens[0])
        else:
            # C, C++, Java, JS: identifier before optional default `= ...`
            lhs = cleaned.split("=", 1)[0].strip()
            tokens = re.findall(r"[A-Za-z_]\w*", lhs)
            if tokens:
                names.append(tokens[-1])
    return names


def _eval_condition_display(cond_expr: str, env: dict[str, Any]) -> str:
    """Substitute known scalar variable values into a condition string for readable notes."""
    def _rep(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in env and isinstance(env[name], (int, float, bool)):
            return str(env[name]).lower() if isinstance(env[name], bool) else str(env[name])
        return name

    return re.sub(r"\b([A-Za-z_]\w*)\b", _rep, cond_expr)


class _PythonAstSimulator:
    """Bounded, side-effect-free Python AST execution tracer with beginner explanations."""

    def __init__(self, stdin_input: str = "") -> None:
        self.steps: list[dict[str, Any]] = []
        self.stdout_chunks: list[str] = []
        self.truncated = False
        self.incomplete_output = False
        self.partial_trace = False
        self.has_runtime_error = False
        self.last_term_line: int | None = None
        self.ops_count = 0
        self.next_obj_id = 1
        self.globals: dict[str, Any] = {}
        self.call_stack: list[str] = ["<module>"]
        self.call_frame_stack: list[dict[str, Any]] = []
        self.active_fn_names: list[str] = []
        self.called_fn_names: list[str] = []
        self.stdin_lines: list[str] = stdin_input.splitlines() if stdin_input else []
        self.stdin_idx = 0
        self.needs_input = False
        self.input_prompts: list[str] = []
        self.errors_and_hints: list[dict[str, Any]] = []

    def _bump_op(self) -> None:
        self.ops_count += 1
        if self.ops_count >= MAX_INTERNAL_OPS:
            self.incomplete_output = True
            self.truncated = True
            raise _SimulationLimitReached()

    def _snapshot_variables(self, env: dict[str, Any]) -> dict[str, str]:
        visible: dict[str, str] = {}
        for name, val in env.items():
            if name.startswith("__") or isinstance(val, (_SimClass, _SimFunction)):
                continue
            visible[name] = _format_value(val)
        return visible

    def _build_linked_list_nodes(self, env: dict[str, Any]) -> list[dict[str, Any]]:
        heads: list[tuple[str, _SimInstance]] = [
            (k, v) for k, v in env.items() if isinstance(v, _SimInstance)
        ]
        if not heads:
            return []

        _, root = next(((k, v) for k, v in heads if k == "head"), heads[0])
        chain: list[_SimInstance] = []
        seen_ids: set[int] = set()
        curr: Any = root
        while isinstance(curr, _SimInstance) and curr.obj_id not in seen_ids and len(chain) < 10:
            seen_ids.add(curr.obj_id)
            chain.append(curr)
            curr = curr.attrs.get("next")

        if not any("next" in node.attrs for node in chain):
            return []

        pointers_by_id: dict[int, list[str]] = {n.obj_id: [] for n in chain}
        null_pointers: list[str] = []
        for var_name, val in env.items():
            if isinstance(val, _SimInstance) and val.obj_id in pointers_by_id:
                pointers_by_id[val.obj_id].append(var_name)
            elif val is None and var_name in {"head", "temp", "curr", "current", "ptr", "node"}:
                null_pointers.append(var_name)

        nodes: list[dict[str, Any]] = []
        for idx, node in enumerate(chain, start=1):
            val_repr = str(
                node.attrs.get("data", node.attrs.get("val", node.attrs.get("value", node.obj_id)))
            )
            nodes.append(
                {
                    "id": f"n{idx}",
                    "value": val_repr,
                    "pointers": pointers_by_id[node.obj_id],
                }
            )
        nodes.append({"id": "null", "value": "None", "pointers": null_pointers})
        return nodes

    def _snapshot_call_frames(self, loop_state: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if not self.call_frame_stack:
            return _derive_default_call_frames(self.call_stack, loop_state=loop_state)
        frames: list[dict[str, Any]] = []
        last_idx = len(self.call_frame_stack) - 1
        for i, fr in enumerate(self.call_frame_stack):
            frames.append(
                {
                    "depth": i,
                    "label": fr["label"],
                    "state": "waiting" if (i < last_idx or loop_state is not None) else fr["state"],
                }
            )
        if loop_state is not None:
            it_num = loop_state.get("iteration", 1)
            cond = loop_state.get("condition", "loop")
            frames.append(
                {
                    "depth": len(frames),
                    "label": f"loop iter {it_num}: {cond}",
                    "state": "active",
                }
            )
        return frames

    def _emit(
        self,
        line_number: int,
        process_type: str,
        explanation: str,
        env: dict[str, Any],
        *,
        end_line: int | None = None,
        flow_phase: str,
        flow_badge: str,
        jump_summary: str,
        whats_happening: str | None = None,
        beginner_note: str | None = None,
        whats_not_happening: str = "Execution proceeds sequentially to the next line.",
        changed_variables: list[str] | None = None,
        loop_state: dict[str, Any] | None = None,
        step_error: dict[str, Any] | None = None,
        condition_expression: str | None = None,
        condition_result: str | None = None,
        color_override: str | None = None,
        call_frames: list[dict[str, Any]] | None = None,
        timeline_tag: str | None = None,
        timeline_detail: str | None = None,
    ) -> None:
        if step_error is not None:
            clean_err = dict(step_error)
            if "message" in clean_err and isinstance(clean_err["message"], str):
                clean_err["message"] = clean_err["message"].replace("`", "")
            if "fix_hint" in clean_err and isinstance(clean_err["fix_hint"], str):
                clean_err["fix_hint"] = clean_err["fix_hint"].replace("`", "")
            self.errors_and_hints.append({"line_number": max(1, line_number), **clean_err})
            step_error = clean_err

        if len(self.steps) >= MAX_SIMULATION_STEPS:
            self.truncated = True
            return

        label, default_color = _PROCESS_META[process_type]
        tl_tag, tl_detail = _derive_timeline_fields(
            process_type=process_type,
            flow_phase=flow_phase,
            flow_badge=flow_badge,
            changed_variables=changed_variables,
            jump_summary=jump_summary,
            whats_happening=whats_happening or explanation,
            condition_expression=condition_expression,
            timeline_tag=timeline_tag,
            timeline_detail=timeline_detail,
        )
        start_ln_val = max(1, line_number)
        end_ln_val = max(start_ln_val, end_line or start_ln_val)
        self.steps.append(
            {
                "step_number": len(self.steps) + 1,
                "line_number": start_ln_val,
                "end_line": end_ln_val,
                "next_line_number": None,
                "process_type": process_type,
                "process_label": label,
                "color_token": color_override or default_color,
                "flow_phase": flow_phase,
                "flow_badge": flow_badge,
                "timeline_tag": tl_tag,
                "timeline_detail": tl_detail,
                "condition_expression": condition_expression,
                "condition_result": condition_result,
                "jump_summary": jump_summary,
                "explanation": explanation,
                "whats_happening": whats_happening or explanation,
                "beginner_note": beginner_note or explanation,
                "whats_not_happening": whats_not_happening,
                "changed_variables": list(changed_variables or []),
                "loop_state": loop_state,
                "step_error": step_error,
                "variables": self._snapshot_variables(env),
                "call_stack": list(self.call_stack),
                "call_frames": (
                    [dict(f) for f in call_frames]
                    if call_frames is not None
                    else self._snapshot_call_frames(loop_state=loop_state)
                ),
                "linked_list_nodes": self._build_linked_list_nodes(env),
                "stdout_snapshot": "".join(self.stdout_chunks),
            }
        )

    def _new_instance(self, cls: _SimClass, args: list[Any], line: int) -> _SimInstance:
        inst = _SimInstance(cls.name, self.next_obj_id)
        self.next_obj_id += 1
        init_fn = cls.methods.get("__init__")
        if init_fn is not None:
            self._call_ast_function(
                init_fn,
                [inst, *args],
                self.globals,
                call_line=line,
                emit_call=False,
            )
        return inst

    def _eval_expr(self, node: ast.expr, env: dict[str, Any]) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for val in node.values:
                if isinstance(val, ast.Constant):
                    parts.append(str(val.value))
                elif isinstance(val, ast.FormattedValue):
                    ev = self._eval_expr(val.value, env)
                    _ensure_initialized_value(ev)
                    parts.append(ev.placeholder_text() if isinstance(ev, _MissingValue) else str(ev))
            return "".join(parts)
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            if node.id in self.globals:
                return self.globals[node.id]
            raise _SimStaticError(
                "Undefined Variable",
                f"Variable '{node.id}' is referenced before assignment at line {node.lineno}.",
                f"Assign a value to '{node.id}' before using it on line {node.lineno}.",
                line=node.lineno,
            )
        if isinstance(node, ast.List):
            return [self._eval_expr(el, env) for el in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(self._eval_expr(el, env) for el in node.elts)
        if isinstance(node, ast.Dict):
            return {
                self._eval_expr(k, env): self._eval_expr(v, env)
                for k, v in zip(node.keys, node.values)
                if k is not None
            }
        if isinstance(node, ast.Attribute):
            owner = self._eval_expr(node.value, env)
            if isinstance(owner, _SimInstance):
                if node.attr not in owner.attrs:
                    raise _SimStaticError(
                        "Missing Attribute",
                        f"'{owner.class_name}' object has no attribute '{node.attr}' at line {node.lineno}.",
                        f"Initialize 'self.{node.attr}' in __init__ before accessing it.",
                        line=node.lineno,
                    )
                return owner.attrs[node.attr]
            if owner is None:
                raise _SimStaticError(
                    "Null Pointer / AttributeError",
                    f"Attempted to read '.{node.attr}' on `None` at line {node.lineno}.",
                    f"Check `is not None` before accessing `.{node.attr}`.",
                    line=node.lineno,
                )
            raise _SimUnsupportedError(
                "Unsupported Python Attribute",
                f"Attribute access '.{node.attr}' on line {node.lineno} is not supported in bounded Python tracing.",
                "Use standard objects, Node attributes, or lists defined directly in your code.",
                line=node.lineno,
            )
        if isinstance(node, ast.Subscript):
            target = self._eval_expr(node.value, env)
            if isinstance(node.slice, ast.Slice):
                lower = self._eval_expr(node.slice.lower, env) if node.slice.lower else None
                upper = self._eval_expr(node.slice.upper, env) if node.slice.upper else None
                step = self._eval_expr(node.slice.step, env) if node.slice.step else None
                return target[lower:upper:step]
            idx = self._eval_expr(node.slice, env)
            try:
                return target[idx]
            except (IndexError, KeyError, TypeError) as exc:
                tname = node.value.id if isinstance(node.value, ast.Name) else "collection"
                size_info = f" (length {len(target)})" if hasattr(target, "__len__") else ""
                raise _SimStaticError(
                    "Index Out of Bounds",
                    f"Index `{idx}` is out of bounds for `{tname}`{size_info} at line {node.lineno}.",
                    f"Ensure index `{idx}` stays within valid bounds for `{tname}`.",
                    line=node.lineno,
                ) from exc
        if isinstance(node, ast.UnaryOp):
            operand = self._eval_expr(node.operand, env)
            if isinstance(operand, _MissingValue):
                return operand
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.Not):
                return not operand
        if isinstance(node, ast.BinOp):
            left = self._eval_expr(node.left, env)
            right = self._eval_expr(node.right, env)
            missing = _combine_missing(left, right)
            if missing is not None:
                return missing
            return self._apply_binop(node.op, left, right, line=node.lineno)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                val: Any = True
                for v in node.values:
                    val = self._eval_expr(v, env)
                    if not val:
                        return val
                return val
            if isinstance(node.op, ast.Or):
                val = False
                for v in node.values:
                    val = self._eval_expr(v, env)
                    if val:
                        return val
                return val
        if isinstance(node, ast.Compare):
            left = self._eval_expr(node.left, env)
            for op, comp_node in zip(node.ops, node.comparators):
                right = self._eval_expr(comp_node, env)
                if isinstance(left, _MissingValue) or isinstance(right, _MissingValue):
                    return False
                if not self._apply_cmp(op, left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call):
            return self._eval_call(node, env)
        if isinstance(node, ast.IfExp):
            cond = self._eval_expr(node.test, env)
            return self._eval_expr(node.body if cond else node.orelse, env)
        raise _SimUnsupportedError(
            "Unsupported Python Expression",
            f"Expression '{type(node).__name__}' on line {node.lineno} is outside bounded static tracing.",
            "Replace comprehensions, lambdas, or dynamic expressions with explicit loops or named variables.",
            line=node.lineno,
        )

    @staticmethod
    def _apply_binop(op: ast.operator, left: Any, right: Any, line: int | None = None) -> Any:
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        if isinstance(op, ast.Div):
            if right == 0:
                raise _SimStaticError("Division by Zero", "Division by 0 at runtime.", "Ensure divisor is non-zero.", line=line)
            return left / right
        if isinstance(op, ast.FloorDiv):
            if right == 0:
                raise _SimStaticError("Division by Zero", "Integer division by 0 at runtime.", "Ensure divisor is non-zero.", line=line)
            return left // right
        if isinstance(op, ast.Mod):
            if right == 0:
                raise _SimStaticError("Modulo by Zero", "Modulo by 0 at runtime.", "Ensure divisor is non-zero.", line=line)
            return left % right
        if isinstance(op, ast.Pow):
            if isinstance(right, (int, float)) and abs(right) > 64:
                raise _SimStaticError(
                    "Exponent Limit Exceeded",
                    f"Exponent {right} exceeds bounded static trace limit (max 64).",
                    "Use a smaller exponent for bounded simulation.",
                    line=line,
                )
            return left**right
        if isinstance(op, ast.BitAnd):
            return left & right
        if isinstance(op, ast.BitOr):
            return left | right
        if isinstance(op, ast.BitXor):
            return left ^ right
        if isinstance(op, ast.LShift):
            return left << right
        if isinstance(op, ast.RShift):
            return left >> right
        raise _SimUnsupportedError(
            "Unsupported Operator",
            f"Binary operator '{type(op).__name__}' on line {line or 1} is outside bounded static tracing.",
            "Use standard arithmetic (+, -, *, /, //, %, **) or bitwise integer operators.",
            line=line,
        )

    @staticmethod
    def _apply_cmp(op: ast.cmpop, left: Any, right: Any) -> bool:
        if isinstance(op, ast.Eq):
            return bool(left == right)
        if isinstance(op, ast.NotEq):
            return bool(left != right)
        if isinstance(op, ast.Lt):
            return bool(left < right)
        if isinstance(op, ast.LtE):
            return bool(left <= right)
        if isinstance(op, ast.Gt):
            return bool(left > right)
        if isinstance(op, ast.GtE):
            return bool(left >= right)
        if isinstance(op, ast.Is):
            return left is right
        if isinstance(op, ast.IsNot):
            return left is not right
        if isinstance(op, ast.In):
            return left in right
        if isinstance(op, ast.NotIn):
            return left not in right
        raise _SimUnsupportedError(
            "Unsupported Comparison",
            f"Comparison operator '{type(op).__name__}' is outside bounded static tracing.",
            "Use standard comparisons (==, !=, <, <=, >, >=, is, in).",
        )

    def _eval_call(self, node: ast.Call, env: dict[str, Any]) -> Any:
        if isinstance(node.func, ast.Attribute):
            owner_expr = node.func.value
            owner_val = self._eval_expr(owner_expr, env)
            attr = node.func.attr
            args = [self._eval_expr(a, env) for a in node.args]
            if isinstance(owner_val, list):
                if attr == "sort":
                    rev_kw = next((kw for kw in node.keywords if kw.arg == "reverse"), None)
                    rev = bool(self._eval_expr(rev_kw.value, env)) if rev_kw else False
                    owner_val.sort(reverse=rev)
                    arr_name = owner_expr.id if isinstance(owner_expr, ast.Name) else "list"
                    self._emit(
                        node.lineno,
                        "DS_UPDATE",
                        f"Sorted `{arr_name}` in place.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="SORT",
                        timeline_tag="DS Update",
                        timeline_detail=f"{arr_name}.sort()",
                        jump_summary=f"Sorted {arr_name} at Line {node.lineno}",
                        whats_happening=f"Sorting `{arr_name}` in place",
                        beginner_note=f"Sorted `{arr_name}` in place -> `{arr_name}` is now `{_format_value(owner_val)}`.",
                        whats_not_happening="Returns `None` and mutates the existing list directly.",
                        changed_variables=[arr_name] if isinstance(owner_expr, ast.Name) else [],
                    )
                    return None
                if attr == "append" and len(args) == 1:
                    owner_val.append(args[0])
                    arr_name = owner_expr.id if isinstance(owner_expr, ast.Name) else "list"
                    self._emit(
                        node.lineno,
                        "DS_UPDATE",
                        f"Appended `{_format_value(args[0])}` to `{arr_name}`.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="APPEND",
                        timeline_tag="DS Update",
                        timeline_detail=f"{arr_name}.append(...)",
                        jump_summary=f"Appended to {arr_name} at Line {node.lineno}",
                        whats_happening=f"Appending to `{arr_name}`",
                        beginner_note=f"Appended `{_format_value(args[0])}` -> `{arr_name}` is now `{_format_value(owner_val)}`.",
                        changed_variables=[arr_name] if isinstance(owner_expr, ast.Name) else [],
                    )
                    return None
                if attr == "pop":
                    popped = owner_val.pop(args[0]) if args else owner_val.pop()
                    return popped
            if isinstance(owner_val, str) and attr == "join" and len(args) == 1:
                return owner_val.join(_format_display_value(x) for x in args[0])
            raise _SimUnsupportedError(
                "Unsupported Python Call",
                f"Method call '.{attr}()' on line {node.lineno} is outside bounded static tracing.",
                "Use core list methods (sort, append, pop), string join, or functions defined directly in your code.",
                line=node.lineno,
            )

        if not isinstance(node.func, ast.Name):
            raise _SimUnsupportedError(
                "Unsupported Python Call",
                f"Call target on line {node.lineno} cannot be traced statically.",
                "Invoke a named function or supported built-in directly.",
                line=node.lineno,
            )
        fn_name = node.func.id

        if fn_name == "input":
            prompt_text = str(self._eval_expr(node.args[0], env)) if node.args else ""
            if prompt_text:
                self.stdout_chunks.append(prompt_text)
            if self.stdin_idx < len(self.stdin_lines):
                val = self.stdin_lines[self.stdin_idx]
                self.stdin_idx += 1
                self._emit(
                    node.lineno,
                    "INPUT_READ",
                    f"Read input `{val}` from stdin.",
                    env,
                    flow_phase="BODY_EXECUTE",
                    flow_badge="INPUT",
                    jump_summary=f"Read '{val}' from stdin at Line {node.lineno}",
                    whats_happening="Reading User Input via input()",
                    beginner_note=f"Captured '{val}' from Program Input (stdin).",
                    whats_not_happening="Does not validate numeric format until converted (e.g., via int()).",
                )
                return val

            self.needs_input = True
            label = prompt_text.strip() or "input value"
            self.input_prompts.append(label)
            self._emit(
                node.lineno,
                "INPUT_READ",
                "Program is waiting for user input via input().",
                env,
                flow_phase="BODY_EXECUTE",
                flow_badge="INPUT",
                jump_summary=f"Paused at Line {node.lineno} waiting for stdin",
                whats_happening="Waiting for Program Input (stdin)",
                beginner_note="input() pauses execution until a line is supplied in Program Input.",
                whats_not_happening="Dependent calculations cannot evaluate an exact number until input is provided.",
            )
            return _MissingValue(("input",), reason="awaiting_input")

        args = [self._eval_expr(arg, env) for arg in node.args]

        if fn_name == "print":
            for el in args:
                _ensure_initialized_value(el)
            rendered = " ".join(
                el.placeholder_text()
                if isinstance(el, _MissingValue)
                else (el if isinstance(el, str) else _format_value(el))
                for el in args
            )
            end_kw = next((kw for kw in node.keywords if kw.arg == "end"), None)
            end_str = "\n" if end_kw is None else str(self._eval_expr(end_kw.value, env))
            self.stdout_chunks.append(f"{rendered}{end_str}")
            self._emit(
                node.lineno,
                "CONSOLE_OUTPUT",
                f"Printed `{rendered}` to stdout.",
                env,
                flow_phase="BODY_EXECUTE",
                flow_badge="PRINT",
                jump_summary=f"Printed '{rendered}' at Line {node.lineno}",
                whats_happening="Printing Output to Console",
                beginner_note=f"Displayed `{rendered}` on stdout.",
                whats_not_happening="Does not modify variables or return a value to the caller.",
            )
            return None
        if fn_name == "len":
            return len(args[0])
        if fn_name == "range":
            return list(range(*args))
        if fn_name == "int":
            if isinstance(args[0], _MissingValue):
                return args[0]
            try:
                return int(args[0])
            except (ValueError, TypeError) as exc:
                raise _SimStaticError(
                    "Invalid Integer Conversion",
                    f"Cannot convert `{args[0]}` to an integer at line {node.lineno}.",
                    "Enter a whole number in Program Input (stdin).",
                    line=node.lineno,
                ) from exc
        if fn_name == "str":
            _ensure_initialized_value(args[0])
            return args[0].placeholder_text() if isinstance(args[0], _MissingValue) else str(args[0])
        if fn_name == "float":
            if isinstance(args[0], _MissingValue):
                return args[0]
            try:
                return float(args[0])
            except (ValueError, TypeError) as exc:
                raise _SimStaticError(
                    "Invalid Float Conversion",
                    f"Cannot convert `{args[0]}` to a decimal number at line {node.lineno}.",
                    "Enter a numeric value in Program Input (stdin).",
                    line=node.lineno,
                ) from exc
        if fn_name == "bool":
            return bool(args[0])
        if fn_name == "min":
            if node.keywords:
                raise _SimUnsupportedError(
                    "Unsupported Built-in Keyword Argument",
                    f"Keyword arguments in min() on line {node.lineno} are outside bounded static tracing.",
                    "Call min() directly with values or a list without key= callbacks.",
                    line=node.lineno,
                )
            return min(*args) if len(args) > 1 else min(args[0])
        if fn_name == "max":
            if node.keywords:
                raise _SimUnsupportedError(
                    "Unsupported Built-in Keyword Argument",
                    f"Keyword arguments in max() on line {node.lineno} are outside bounded static tracing.",
                    "Call max() directly with values or a list without key= callbacks.",
                    line=node.lineno,
                )
            return max(*args) if len(args) > 1 else max(args[0])
        if fn_name == "sorted":
            unknown_kw = [kw.arg for kw in node.keywords if kw.arg != "reverse"]
            if unknown_kw:
                raise _SimUnsupportedError(
                    "Unsupported Built-in Keyword Argument",
                    f"Keyword argument '{unknown_kw[0]}' in sorted() on line {node.lineno} is not supported statically.",
                    "Use sorted(items) or sorted(items, reverse=True) without custom key= functions.",
                    line=node.lineno,
                )
            rev_kw = next((kw for kw in node.keywords if kw.arg == "reverse"), None)
            rev = bool(self._eval_expr(rev_kw.value, env)) if rev_kw else False
            return sorted(args[0], reverse=rev)

        target = env.get(fn_name, self.globals.get(fn_name))
        if isinstance(target, _SimClass):
            return self._new_instance(target, args, node.lineno)
        if isinstance(target, _SimFunction):
            return self._call_ast_function(
                target.node,
                args,
                target.closure_env,
                call_line=node.lineno,
                emit_call=True,
            )
        raise _SimUnsupportedError(
            "Unsupported Python Function",
            f"Function '{fn_name}' on line {node.lineno} is not defined in this snippet or supported built-ins.",
            f"Define '{fn_name}' directly in your code before calling it.",
            line=node.lineno,
        )

    def _call_ast_function(
        self,
        func_node: ast.FunctionDef,
        args: list[Any],
        closure_env: dict[str, Any],
        call_line: int,
        emit_call: bool = True,
    ) -> Any:
        if len(self.call_stack) >= MAX_SIM_CALL_DEPTH:
            raise _SimStaticError(
                "Call Stack Limit Exceeded",
                f"Maximum simulated call stack depth ({MAX_SIM_CALL_DEPTH}) exceeded at line {call_line}.",
                "Check base conditions or reduce nested call depth.",
                line=call_line,
            )

        local_env: dict[str, Any] = dict(closure_env)
        param_names = [arg.arg for arg in func_node.args.args]
        bound_pairs: list[str] = []
        changed_params: list[str] = []
        for idx, pname in enumerate(param_names):
            val = args[idx] if idx < len(args) else None
            local_env[pname] = val
            if pname != "self":
                bound_pairs.append(f"{pname}={_format_value(val)}")
                changed_params.append(pname)

        is_recursive = func_node.name in self.active_fn_names
        if is_recursive and self.active_fn_names.count(func_node.name) >= MAX_RECURSION_TRACE_DEPTH:
            raise _SimStaticError(
                "Recursion Depth Cap Reached",
                f"Recursive calls to `{func_node.name}()` exceeded maximum trace depth of {MAX_RECURSION_TRACE_DEPTH}.",
                "Verify your base/halting condition reduces the argument toward termination.",
                line=call_line,
            )

        frame_label = f"{func_node.name}({', '.join(bound_pairs)})"
        compact_args = ", ".join(_format_value(args[i]) for i, p in enumerate(param_names) if p != "self" and i < len(args))
        compact_call = f"{func_node.name}({compact_args})"
        self.call_stack.append(frame_label)
        self.active_fn_names.append(func_node.name)
        self.called_fn_names.append(func_node.name)
        if emit_call:
            self.call_frame_stack.append(
                {
                    "name": func_node.name,
                    "param_names": [p for p in param_names if p != "self"],
                    "call_expr": compact_call,
                    "label": compact_call,
                    "state": "active",
                }
            )

        if emit_call:
            phase = "RECURSIVE_CALL" if is_recursive else "FUNCTION_CALL"
            badge = "RECUR" if is_recursive else "CALL"
            self._emit(
                func_node.lineno,
                "FUNCTION_CALL",
                f"Entered `{frame_label}` from line {call_line}.",
                local_env,
                flow_phase=phase,
                flow_badge=badge,
                jump_summary=f"Line {call_line} -> Entering {frame_label} at Line {func_node.lineno}",
                whats_happening=f"Calling `{compact_call}`",
                beginner_note=f"Entered `{compact_call}` with its own local variable scope.",
                whats_not_happening="Caller waits paused on the call stack until this function returns.",
                changed_variables=changed_params,
            )

        ret_val: Any = None
        try:
            for stmt in func_node.body:
                self._exec_stmt(stmt, local_env)
            if emit_call:
                end_ln = func_node.end_lineno or func_node.lineno
                self._emit(
                    end_ln,
                    "RETURN",
                    f"Finished `{func_node.name}` and returned `None`.",
                    local_env,
                    flow_phase="RETURN",
                    flow_badge="RET",
                    jump_summary=f"Completed {func_node.name} at Line {end_ln} -> Returning None",
                    whats_happening=f"Finishing `{func_node.name}()`",
                    beginner_note=f"`{func_node.name}` reached the end of its body and returned `None`.",
                    whats_not_happening="No explicit return value was produced.",
                )
        except _ReturnSignal as sig:
            ret_val = sig.value
        finally:
            if emit_call and self.call_frame_stack:
                self.call_frame_stack.pop()
            self.active_fn_names.pop()
            self.call_stack.pop()
        return ret_val

    def _exec_assign_target(self, target: ast.expr, value: Any, env: dict[str, Any]) -> tuple[bool, str, list[str]]:
        if isinstance(target, ast.Name):
            env[target.id] = value
            return False, target.id, [target.id]
        if isinstance(target, (ast.Tuple, ast.List)):
            if not isinstance(value, (tuple, list)) or len(target.elts) != len(value):
                raise _SimStaticError(
                    "Unpacking Mismatch",
                    f"Cannot unpack value into {len(target.elts)} target(s) at line {target.lineno}.",
                    "Ensure both sides of the assignment have the same number of elements.",
                    line=target.lineno,
                )
            labels: list[str] = []
            changed: list[str] = []
            for sub_target, sub_val in zip(target.elts, value):
                _, sub_lbl, sub_ch = self._exec_assign_target(sub_target, sub_val, env)
                labels.append(sub_lbl)
                changed.extend(sub_ch)
            return False, ", ".join(labels), changed
        if isinstance(target, ast.Subscript):
            container = self._eval_expr(target.value, env)
            index = self._eval_expr(target.slice, env)
            base_name = target.value.id if isinstance(target.value, ast.Name) else ast.unparse(target.value)
            if isinstance(container, list) and isinstance(index, int):
                if index < -len(container) or index >= len(container):
                    raise _SimStaticError(
                        "Index Out of Bounds",
                        f"Index `{index}` is out of bounds for `{base_name}` (length {len(container)}) at line {target.lineno}.",
                        f"Keep index `{index}` within `0` to `{max(0, len(container) - 1)}`.",
                        line=target.lineno,
                    )
            try:
                container[index] = value
            except (IndexError, TypeError) as exc:
                raise _SimStaticError(
                    "Index Out of Bounds",
                    f"Cannot assign index `{index}` on `{base_name}` at line {target.lineno}.",
                    f"Check bounds before writing to `{base_name}`.",
                    line=target.lineno,
                ) from exc
            changed_root = [target.value.id] if isinstance(target.value, ast.Name) else []
            return False, f"{ast.unparse(target)}", changed_root
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            owner = env.get(target.value.id, self.globals.get(target.value.id))
            if not isinstance(owner, _SimInstance):
                raise _SimUnsupportedError(
                    "Unsupported Assignment Target",
                    f"Cannot assign attribute '.{target.attr}' on non-instance at line {target.lineno}.",
                    "Assign attributes only on instances of classes defined in your code.",
                    line=target.lineno,
                )
            owner.attrs[target.attr] = value
            return True, f"{target.value.id}.{target.attr}", [target.value.id]
        raise _SimUnsupportedError(
            "Unsupported Assignment Target",
            f"Assignment target '{type(target).__name__}' on line {target.lineno} is outside bounded static tracing.",
            "Assign directly to variables, tuple elements, list indices, or object attributes.",
            line=target.lineno,
        )

    @staticmethod
    def _is_pointer_advance(target: ast.expr, value_node: ast.expr) -> bool:
        return (
            isinstance(target, ast.Name)
            and isinstance(value_node, ast.Attribute)
            and isinstance(value_node.value, ast.Name)
            and target.id == value_node.value.id
            and value_node.attr in {"next", "next_node", "nxt"}
        )

    def _exec_stmt(self, stmt: ast.stmt, env: dict[str, Any]) -> None:
        self._bump_op()
        if isinstance(stmt, ast.Import):
            mod_list = [alias.name for alias in stmt.names]
            non_typing = [m for m in mod_list if m not in {"typing", "__future__"}]
            if non_typing:
                raise _SimUnsupportedError(
                    "External Import Not Traced",
                    f"External module import '{', '.join(non_typing)}' on line {stmt.lineno} cannot execute in bounded static mode.",
                    "Keep algorithms self-contained using Python built-ins (range, len, min, max, sum, abs, print, input) for full tracing.",
                    line=stmt.lineno,
                )
            mod_names = ", ".join(mod_list)
            self._emit(
                stmt.lineno,
                "PREPROCESSOR",
                f"Imported `{mod_names}`.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="IMP",
                timeline_tag="Import",
                timeline_detail=f"Import: {mod_names}",
                jump_summary=f"Import: {mod_names} at Line {stmt.lineno}",
                whats_happening=f"Importing `{mod_names}`",
                beginner_note=f"Makes type annotations from `{mod_names}` available in this module.",
                whats_not_happening="Does not execute functions or print anything yet.",
                call_frames=[{"depth": 0, "label": f"Import: {mod_names}", "state": "active"}],
            )
            return

        if isinstance(stmt, ast.ImportFrom):
            mod = stmt.module or ""
            names = ", ".join(alias.name for alias in stmt.names)
            if mod not in {"typing", "__future__"}:
                raise _SimUnsupportedError(
                    "External Import Not Traced",
                    f"Import 'from {mod} import {names}' on line {stmt.lineno} cannot execute in bounded static mode.",
                    "Keep algorithms self-contained using Python built-ins (range, len, min, max, sum, abs, print, input) for full tracing.",
                    line=stmt.lineno,
                )
            imp_lbl = f"From {mod} import {names}" if mod else f"Import: {names}"
            self._emit(
                stmt.lineno,
                "PREPROCESSOR",
                f"{imp_lbl}.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="IMP",
                timeline_tag="Import",
                timeline_detail=imp_lbl,
                jump_summary=f"{imp_lbl} at Line {stmt.lineno}",
                whats_happening=imp_lbl,
                beginner_note=f"Imports type annotations `{names}` from `{mod}` into scope.",
                whats_not_happening="Does not execute functions or print anything yet.",
                call_frames=[{"depth": 0, "label": imp_lbl, "state": "active"}],
            )
            return

        if isinstance(stmt, ast.ClassDef):
            if stmt.decorator_list:
                raise _SimUnsupportedError(
                    "Unsupported Decorator",
                    f"Class decorator on '{stmt.name}' (line {stmt.lineno}) is outside bounded static tracing.",
                    "Remove decorators or define plain Python classes directly.",
                    line=stmt.lineno,
                )
            methods = {item.name: item for item in stmt.body if isinstance(item, ast.FunctionDef)}
            env[stmt.name] = _SimClass(stmt.name, methods)
            return

        if isinstance(stmt, ast.FunctionDef):
            if stmt.decorator_list:
                raise _SimUnsupportedError(
                    "Unsupported Decorator",
                    f"Decorator on function '{stmt.name}' (line {stmt.lineno}) is outside bounded static tracing.",
                    "Remove decorators (such as @lru_cache) or inline helper logic for step-by-step tracing.",
                    line=stmt.lineno,
                )
            env[stmt.name] = _SimFunction(stmt, env)
            self._emit(
                stmt.lineno,
                "FUNCTION_DEF",
                f"Registered function `{stmt.name}`.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="START",
                jump_summary=f"Defined {stmt.name} at Line {stmt.lineno}",
                whats_happening=f"Defining Function {stmt.name}()",
                beginner_note=f"Python stores `{stmt.name}` in memory so it can be called later.",
                whats_not_happening=f"{stmt.name}() is only defined here — its body does NOT run until called.",
            )
            return

        if isinstance(stmt, ast.Assign):
            val = self._eval_expr(stmt.value, env)
            for target in stmt.targets:
                _, label, changed = self._exec_assign_target(target, val, env)
                changed = list(dict.fromkeys(changed))
                if self._is_pointer_advance(target, stmt.value):
                    self._emit(
                        stmt.lineno,
                        "POINTER_ADVANCE",
                        f"Advanced pointer `{label}` to `{_format_value(val)}`.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="PTR",
                        jump_summary=f"Updated {label} -> {_format_value(val)} at Line {stmt.lineno}",
                        whats_happening=f"Advancing Pointer {label}",
                        beginner_note=f"`{label}` moves forward to `{_format_value(val)}`.",
                        whats_not_happening="Previous nodes are untouched; only the pointer reference moved.",
                        changed_variables=changed,
                    )
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id.lower() in {"dp", "memo", "cache", "tab", "table"}:
                    self._emit(
                        stmt.lineno,
                        "DP_TRANSITION",
                        f"Updated DP state `{label} = {_format_value(val)}`.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="DP STATE TRANSITION",
                        timeline_tag="DP State",
                        timeline_detail=f"{label} = {_format_value(val)}",
                        jump_summary=f"DP transition {label} = {_format_value(val)} at Line {stmt.lineno}",
                        whats_happening=f"DP State Transition: `{label}` = `{_format_value(val)}`",
                        beginner_note=f"Computed and memoized subproblem state `{label}` = `{_format_value(val)}`.",
                        whats_not_happening="Does not recompute earlier DP states.",
                        changed_variables=changed or [target.value.id],
                    )
                elif isinstance(target, ast.Subscript) or any(isinstance(t, ast.Subscript) for t in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [])):
                    arr_note = (
                        f"Updated `{label}` to `{_format_value(val)}` -> `{changed[0]}` is now `{_format_value(env.get(changed[0]))}`."
                        if changed and changed[0] in env
                        else f"Updated `{label}` to `{_format_value(val)}`."
                    )
                    self._emit(
                        stmt.lineno,
                        "DS_UPDATE",
                        f"Updated `{label}`.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="UPDATE",
                        timeline_tag="DS Update",
                        timeline_detail=f"{label} = {_format_value(val)}",
                        jump_summary=f"Updated {label} at Line {stmt.lineno}",
                        whats_happening=f"Updating `{label}`",
                        beginner_note=arr_note,
                        whats_not_happening="Other elements remain unchanged.",
                        changed_variables=changed,
                    )
                else:
                    is_init = len(self.call_stack) == 1 or len(self.steps) <= 3
                    self._emit(
                        stmt.lineno,
                        "VARIABLE_ASSIGN",
                        f"Assigned `{label} = {_format_value(val)}`.",
                        env,
                        flow_phase="INITIALIZE" if is_init else "BODY_EXECUTE",
                        flow_badge="INIT" if is_init else "ASSIGN",
                        jump_summary=f"Assigned {label} = {_format_value(val)} at Line {stmt.lineno}",
                        whats_happening=f"Assigning {label} = {_format_value(val)}",
                        beginner_note=f"Stored `{_format_value(val)}` inside variable `{label}`.",
                        whats_not_happening="Nothing is printed to stdout by an assignment statement.",
                        changed_variables=changed,
                    )
            return

        if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            val = self._eval_expr(stmt.value, env)
            _, label, changed = self._exec_assign_target(stmt.target, val, env)
            self._emit(
                stmt.lineno,
                "VARIABLE_ASSIGN",
                f"Assigned `{label} = {_format_value(val)}`.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="INIT",
                jump_summary=f"Assigned {label} = {_format_value(val)} at Line {stmt.lineno}",
                whats_happening=f"Initializing {label}",
                beginner_note=f"Initialized `{label}` with value `{_format_value(val)}`.",
                whats_not_happening="Does not output anything yet.",
                changed_variables=changed,
            )
            return

        if isinstance(stmt, ast.AugAssign):
            cur = self._eval_expr(stmt.target, env)  # type: ignore[arg-type]
            rhs = self._eval_expr(stmt.value, env)
            missing = _combine_missing(cur, rhs)
            new_val = missing if missing is not None else self._apply_binop(stmt.op, cur, rhs, line=stmt.lineno)
            _, label, changed = self._exec_assign_target(stmt.target, new_val, env)
            self._emit(
                stmt.lineno,
                "VARIABLE_ASSIGN",
                f"Updated `{label}` to `{_format_value(new_val)}`.",
                env,
                flow_phase="BODY_EXECUTE",
                flow_badge="ASSIGN",
                jump_summary=f"Updated {label} = {_format_value(new_val)} at Line {stmt.lineno}",
                whats_happening=f"Updating {label}",
                beginner_note=f"Recomputed `{label}` and stored `{_format_value(new_val)}`.",
                whats_not_happening="Does not print until an explicit print() call runs.",
                changed_variables=changed,
            )
            return

        if isinstance(stmt, ast.Expr):
            try:
                self._eval_expr(stmt.value, env)
            except ValueError as exc:
                if (
                    isinstance(stmt.value, ast.Call)
                    and isinstance(stmt.value.func, ast.Name)
                    and stmt.value.func.id == "print"
                    and not isinstance(exc, _SimStaticError)
                ):
                    self.partial_trace = True
                    raise _SimStaticError(
                        "Unsupported output expression",
                        f"Could not evaluate `print(...)` on line {stmt.lineno}: {exc}",
                        "Use standard variables, array indexing, or basic expressions inside `print()`.",
                        line=stmt.lineno,
                    ) from exc
                raise
            return

        if isinstance(stmt, ast.If):
            cond = bool(self._eval_expr(stmt.test, env))
            cond_src = ast.unparse(stmt.test)
            cond_eval = _eval_condition_display(cond_src, env)
            if cond:
                env["__last_cond_eval"] = cond_eval
            next_ln = (
                stmt.body[0].lineno
                if cond and stmt.body
                else stmt.orelse[0].lineno
                if (not cond and stmt.orelse)
                else (stmt.end_lineno or stmt.lineno)
            )
            if cond and stmt.orelse:
                else_start = stmt.orelse[0].lineno
                else_end = stmt.orelse[-1].end_lineno or else_start
                not_happening = f"The `else` branch (L{else_start}–L{else_end}) is skipped because `{cond_eval}` is `true`."
            elif not cond and stmt.body:
                body_start = stmt.body[0].lineno
                body_end = stmt.body[-1].end_lineno or body_start
                not_happening = f"The `if` body (L{body_start}–L{body_end}) is skipped because `{cond_eval}` is `false`."
            else:
                not_happening = "Only one branch of a conditional can execute per check."

            self._emit(
                stmt.lineno,
                "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                f"Branch condition `{cond_src}` evaluated to `{cond}`.",
                env,
                flow_phase="CONDITION_EVAL",
                flow_badge="COND",
                condition_expression=cond_src,
                condition_result="TRUE" if cond else "FALSE",
                jump_summary=f"Condition `{cond_src}` is {'True' if cond else 'False'} -> Jumping to Line {next_ln}",
                whats_happening=f"Checking if `{cond_src}`",
                beginner_note=f"`{cond_eval}` is `{'true' if cond else 'false'}`, so execution enters the `{'if' if cond else 'else'}` branch.",
                whats_not_happening=not_happening,
            )
            branch = stmt.body if cond else stmt.orelse
            for sub in branch:
                self._exec_stmt(sub, env)
            return

        if isinstance(stmt, ast.While):
            if stmt.orelse:
                raise _SimUnsupportedError(
                    "Unsupported Loop Else",
                    f"`while ... else` on line {stmt.lineno} is outside bounded static tracing.",
                    "Move the loop-exit check to an explicit `if` statement after the loop.",
                    line=stmt.lineno,
                )
            cond_src = ast.unparse(stmt.test)
            iteration = 0
            while True:
                self._bump_op()
                cond = bool(self._eval_expr(stmt.test, env))
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                if cond:
                    iteration += 1
                self._emit(
                    stmt.lineno,
                    "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                    f"Loop condition `{cond_src}` evaluated to `{cond}`.",
                    env,
                    flow_phase="CONDITION_EVAL",
                    flow_badge="LOOP" if cond else "COND",
                    condition_expression=cond_src,
                    condition_result="TRUE" if cond else "FALSE",
                    jump_summary=(
                        f"Condition True -> Entering loop body at Line {body_start}"
                        if cond
                        else f"Condition False -> Exiting loop at Line {stmt.lineno}"
                    ),
                    whats_happening=f"Checking Loop Condition `{cond_src}`",
                    beginner_note=(
                        f"Iteration {iteration}: condition is True, entering loop body."
                        if cond
                        else f"Condition `{cond_src}` is now False, exiting loop."
                    ),
                    whats_not_happening=(
                        "Code after the loop does not run while the loop condition remains True."
                        if cond
                        else "Loop body is skipped now that the condition is False."
                    ),
                    loop_state={
                        "iteration": iteration,
                        "condition": cond_src,
                        "status": "entering_body" if cond else "exiting",
                    },
                )
                if not cond:
                    break
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env)
                except _ContinueSignal:
                    last_ln = stmt.body[-1].end_lineno or stmt.body[-1].lineno if stmt.body else stmt.lineno
                    self._emit(
                        last_ln,
                        "LOOP_ITERATION",
                        f"Continuing loop back to condition at line {stmt.lineno}.",
                        env,
                        flow_phase="LOOP_BACK",
                        flow_badge="BACK",
                        jump_summary=f"Continue at Line {last_ln} -> Looping back to condition at Line {stmt.lineno}",
                        whats_happening=f"Looping Back to Line {stmt.lineno}",
                        beginner_note="Skipping remaining body lines and re-checking the while condition.",
                        whats_not_happening="Loop has not finished yet.",
                        loop_state={"iteration": iteration, "condition": cond_src, "status": "looping_back"},
                    )
                    continue
                except _BreakSignal:
                    break

                last_ln = (stmt.body[-1].end_lineno or stmt.body[-1].lineno) if stmt.body else stmt.lineno
                self._emit(
                    last_ln,
                    "LOOP_ITERATION",
                    f"End of loop body at line {last_ln}; looping back to line {stmt.lineno}.",
                    env,
                    flow_phase="LOOP_BACK",
                    flow_badge="BACK",
                    jump_summary=f"End of loop body at Line {last_ln} -> Looping back to condition at Line {stmt.lineno}",
                    whats_happening=f"End of Iteration {iteration} — Looping Back",
                    beginner_note=f"Finished loop body on Line {last_ln} and jumping back to re-test `{cond_src}`.",
                    whats_not_happening="Statements after the loop wait until the loop exits.",
                    loop_state={"iteration": iteration, "condition": cond_src, "status": "looping_back"},
                )
            return

        if isinstance(stmt, ast.For):
            if stmt.orelse:
                raise _SimUnsupportedError(
                    "Unsupported Loop Else",
                    f"`for ... else` on line {stmt.lineno} is outside bounded static tracing.",
                    "Use a boolean flag variable and an `if` statement after the loop.",
                    line=stmt.lineno,
                )
            iterable = self._eval_expr(stmt.iter, env)
            target_name = stmt.target.id if isinstance(stmt.target, ast.Name) else "item"
            iter_src = f"{target_name} in {ast.unparse(stmt.iter)}"
            for it_idx, item in enumerate(iterable, start=1):
                self._bump_op()
                env[target_name] = item
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                self._emit(
                    stmt.lineno,
                    "LOOP_ITERATION",
                    f"Loop iteration with `{target_name} = {_format_value(item)}`.",
                    env,
                    flow_phase="CONDITION_EVAL",
                    flow_badge="LOOP",
                    condition_expression=iter_src,
                    condition_result="TRUE",
                    jump_summary=f"Next item {target_name}={_format_value(item)} -> Entering body at Line {body_start}",
                    whats_happening=f"Loop Iteration {it_idx} ({target_name} = {_format_value(item)})",
                    beginner_note=f"Assigned next item `{_format_value(item)}` to `{target_name}`.",
                    whats_not_happening="Code after the loop waits until all items finish.",
                    changed_variables=[target_name],
                    loop_state={"iteration": it_idx, "condition": iter_src, "status": "running_body"},
                )
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env)
                except _ContinueSignal:
                    pass
                except _BreakSignal:
                    break

                last_ln = (stmt.body[-1].end_lineno or stmt.body[-1].lineno) if stmt.body else stmt.lineno
                self._emit(
                    last_ln,
                    "LOOP_ITERATION",
                    f"Completed iteration for `{target_name} = {_format_value(item)}`; looping back to line {stmt.lineno}.",
                    env,
                    flow_phase="LOOP_BACK",
                    flow_badge="BACK",
                    jump_summary=f"End of loop body at Line {last_ln} -> Looping back to Line {stmt.lineno}",
                    whats_happening=f"Iteration {it_idx} Complete — Looping Back",
                    beginner_note=f"Jumping back to Line {stmt.lineno} for the next `{target_name}` item.",
                    whats_not_happening="Loop does not exit while more items remain.",
                    loop_state={"iteration": it_idx, "condition": iter_src, "status": "looping_back"},
                )
            self._emit(
                stmt.lineno,
                "CONDITION_FALSE",
                f"Loop `{iter_src}` exhausted all items.",
                env,
                flow_phase="CONDITION_EVAL",
                flow_badge="COND",
                condition_expression=iter_src,
                condition_result="FALSE",
                jump_summary=f"Loop `{iter_src}` complete -> Exiting loop at Line {stmt.lineno}",
                whats_happening=f"Exiting Loop `{iter_src}`",
                beginner_note="No items remain in the sequence, so execution exits the loop.",
                whats_not_happening="Loop body will not run again.",
                loop_state={"iteration": len(iterable), "condition": iter_src, "status": "exiting"},
            )
            return

        if isinstance(stmt, ast.Return):
            # Support step-by-step expansion + unwinding when returning `left op recursive_call(...)`.
            if (
                stmt.value is not None
                and isinstance(stmt.value, ast.BinOp)
                and self.call_frame_stack
            ):
                op_sym_map = {
                    ast.Add: "+",
                    ast.Sub: "-",
                    ast.Mult: "*",
                    ast.Div: "/",
                    ast.FloorDiv: "//",
                    ast.Mod: "%",
                }
                op_sym = op_sym_map.get(type(stmt.value.op))
                right_call = stmt.value.right if isinstance(stmt.value.right, ast.Call) and isinstance(stmt.value.right.func, ast.Name) and stmt.value.right.func.id in self.active_fn_names else None
                left_call = stmt.value.left if isinstance(stmt.value.left, ast.Call) and isinstance(stmt.value.left.func, ast.Name) and stmt.value.left.func.id in self.active_fn_names else None
                if op_sym and (right_call or left_call):
                    active_frame = self.call_frame_stack[-1]
                    curr_call = active_frame["call_expr"]
                    ret_expr_src = ast.unparse(stmt.value)
                    cond_eval = env.get("__last_cond_eval")

                    if right_call is not None:
                        scalar_val = self._eval_expr(stmt.value.left, env)
                        sub_fn_name = right_call.func.id
                        sub_args = [self._eval_expr(a, env) for a in right_call.args]
                        sub_call_str = f"{sub_fn_name}({', '.join(_format_value(a) for a in sub_args)})"
                        active_frame["label"] = f"{curr_call} = {_format_value(scalar_val)} {op_sym} {sub_call_str}"
                        active_frame["state"] = "active"
                        note = (
                            f"`{cond_eval}` is `true`. To return `{ret_expr_src}`, `{curr_call}` first needs the result of `{sub_call_str}`, so it calls itself."
                            if cond_eval
                            else f"To return `{ret_expr_src}`, `{curr_call}` first needs the result of `{sub_call_str}`, so it calls itself."
                        )
                        self._emit(
                            stmt.lineno,
                            "FUNCTION_CALL",
                            f"Expanding `{active_frame['label']}`.",
                            env,
                            flow_phase="RECURSIVE_CALL",
                            flow_badge="RECUR",
                            jump_summary=f"Expanding {active_frame['label']}",
                            whats_happening=f"Expanding `{curr_call}`",
                            beginner_note=note,
                            whats_not_happening=f"`{curr_call}` cannot finish adding until `{sub_call_str}` returns.",
                        )
                        target_fn = env.get(sub_fn_name, self.globals.get(sub_fn_name))
                        assert isinstance(target_fn, _SimFunction)
                        child_val = self._call_ast_function(
                            target_fn.node,
                            sub_args,
                            target_fn.closure_env,
                            call_line=stmt.lineno,
                            emit_call=True,
                        )
                        total_val = self._apply_binop(stmt.value.op, scalar_val, child_val, line=stmt.lineno)
                        active_frame["label"] = f"{curr_call} = {_format_value(scalar_val)} {op_sym} {_format_value(child_val)} = {_format_value(total_val)}"
                        active_frame["state"] = "returning"
                        self._emit(
                            stmt.lineno,
                            "RETURN",
                            f"Unwinding `{active_frame['label']}`.",
                            env,
                            flow_phase="RETURN",
                            flow_badge="RET",
                            jump_summary=f"`{curr_call}` returns {_format_value(total_val)}",
                            whats_happening=f"Returning `{_format_value(total_val)}` from `{curr_call}`",
                            beginner_note=f"`{curr_call}` gets `{_format_value(child_val)}` back, and returns `{_format_value(scalar_val)} {op_sym} {_format_value(child_val)}`, which is `{_format_value(total_val)}`.",
                            whats_not_happening=f"`{sub_call_str}` has finished and is removed from the active call stack.",
                        )
                        raise _ReturnSignal(total_val)

                    if left_call is not None:
                        sub_fn_name = left_call.func.id
                        sub_args = [self._eval_expr(a, env) for a in left_call.args]
                        sub_call_str = f"{sub_fn_name}({', '.join(_format_value(a) for a in sub_args)})"
                        scalar_val = self._eval_expr(stmt.value.right, env)
                        active_frame["label"] = f"{curr_call} = {sub_call_str} {op_sym} {_format_value(scalar_val)}"
                        active_frame["state"] = "active"
                        self._emit(
                            stmt.lineno,
                            "FUNCTION_CALL",
                            f"Expanding `{active_frame['label']}`.",
                            env,
                            flow_phase="RECURSIVE_CALL",
                            flow_badge="RECUR",
                            jump_summary=f"Expanding {active_frame['label']}",
                            whats_happening=f"Expanding `{curr_call}`",
                            beginner_note=f"To return `{ret_expr_src}`, `{curr_call}` first evaluates `{sub_call_str}`.",
                            whats_not_happening=f"`{curr_call}` pauses until `{sub_call_str}` returns.",
                        )
                        target_fn = env.get(sub_fn_name, self.globals.get(sub_fn_name))
                        assert isinstance(target_fn, _SimFunction)
                        child_val = self._call_ast_function(
                            target_fn.node,
                            sub_args,
                            target_fn.closure_env,
                            call_line=stmt.lineno,
                            emit_call=True,
                        )
                        total_val = self._apply_binop(stmt.value.op, child_val, scalar_val, line=stmt.lineno)
                        active_frame["label"] = f"{curr_call} = {_format_value(child_val)} {op_sym} {_format_value(scalar_val)} = {_format_value(total_val)}"
                        active_frame["state"] = "returning"
                        self._emit(
                            stmt.lineno,
                            "RETURN",
                            f"Unwinding `{active_frame['label']}`.",
                            env,
                            flow_phase="RETURN",
                            flow_badge="RET",
                            jump_summary=f"`{curr_call}` returns {_format_value(total_val)}",
                            whats_happening=f"Returning `{_format_value(total_val)}` from `{curr_call}`",
                            beginner_note=f"`{curr_call}` gets `{_format_value(child_val)}` back, and returns `{_format_value(child_val)} {op_sym} {_format_value(scalar_val)}`, which is `{_format_value(total_val)}`.",
                            whats_not_happening=f"`{sub_call_str}` has finished and is removed from the active call stack.",
                        )
                        raise _ReturnSignal(total_val)

            val = self._eval_expr(stmt.value, env) if stmt.value is not None else None
            val_repr = _format_value(val)
            is_base_halting = False
            b_note = f"Function returns `{val_repr}` and exits back to the caller."
            if self.call_frame_stack:
                active_frame = self.call_frame_stack[-1]
                curr_call = active_frame["call_expr"]
                is_recursive_depth = self.active_fn_names.count(active_frame["name"]) >= 2
                if is_recursive_depth and active_frame["param_names"]:
                    p0 = active_frame["param_names"][0]
                    p0_val = _format_value(env.get(p0))
                    active_frame["label"] = f"{curr_call} = {val_repr}"
                    active_frame["state"] = "base_case"
                    is_base_halting = True
                    b_note = (
                        f"Now `{p0}` is `{p0_val}`, so the function does not call itself again. "
                        f"It just returns `{val_repr}`. This is the halting condition."
                    )
                else:
                    active_frame["label"] = f"{curr_call} = {val_repr}"
                    active_frame["state"] = "returning"

            self._emit(
                stmt.lineno,
                "RETURN",
                f"Returned `{val_repr}`.",
                env,
                flow_phase="RETURN",
                flow_badge="RET",
                jump_summary=f"Returning {val_repr} from Line {stmt.lineno}",
                whats_happening="Base Case Reached" if is_base_halting else f"Returning `{val_repr}`",
                beginner_note=b_note,
                whats_not_happening="Any lines after `return` inside this function are skipped.",
            )
            raise _ReturnSignal(val)

        if isinstance(stmt, ast.Break):
            raise _BreakSignal()
        if isinstance(stmt, ast.Continue):
            raise _ContinueSignal()
        if isinstance(stmt, ast.Pass):
            return

        raise _SimUnsupportedError(
            "Unsupported Python Statement",
            f"Statement '{type(stmt).__name__}' on line {stmt.lineno} is outside bounded static tracing.",
            "Rewrite this construct using standard assignments, loops, conditionals, or functions.",
            line=stmt.lineno,
        )

    def _run_default_demo_call_if_needed(self, tree: ast.Module) -> None:
        has_top_level_exec = any(
            not isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.Import, ast.ImportFrom))
            for stmt in tree.body
        )
        if has_top_level_exec:
            return

        fn_list = [v for v in self.globals.values() if isinstance(v, _SimFunction)]
        if not fn_list:
            return
        first_fn = fn_list[0]
        params = [arg.arg for arg in first_fn.node.args.args]
        sample_args: list[Any] = []

        if len(params) == 1:
            p0 = params[0].lower()
            node_cls = next((v for v in self.globals.values() if isinstance(v, _SimClass)), None)
            if node_cls is not None and any(tok in p0 for tok in ("head", "node", "list")):
                n1 = _SimInstance(node_cls.name, self.next_obj_id)
                self.next_obj_id += 1
                n1.attrs["data"] = 10
                n2 = _SimInstance(node_cls.name, self.next_obj_id)
                self.next_obj_id += 1
                n2.attrs["data"] = 20
                n2.attrs["next"] = None
                n1.attrs["next"] = n2
                sample_args = [n1]
            elif p0 in {"n", "num", "x", "k"}:
                sample_args = [4]
            else:
                sample_args = [[5, 2, 8, 1]]
        elif len(params) == 2:
            if "search" in first_fn.node.name.lower() or "target" in params[1].lower():
                sample_args = [[2, 5, 8, 12, 16, 23], 16]
            else:
                sample_args = [[5, 2, 8, 1], 4]

        self._call_ast_function(
            first_fn.node,
            sample_args,
            self.globals,
            call_line=first_fn.node.lineno,
            emit_call=True,
        )

    def run(self, tree: ast.Module) -> None:
        try:
            for stmt in tree.body:
                self._exec_stmt(stmt, self.globals)
            self._run_default_demo_call_if_needed(tree)
            if self.steps:
                last_line = self.steps[-1]["line_number"]
                if tree.body and not isinstance(tree.body[-1], (ast.ClassDef, ast.FunctionDef, ast.For, ast.While)):
                    last_line = tree.body[-1].end_lineno or last_line
                finished_lbl = "main() finished" if "main" in self.called_fn_names else "Script finished"
                self._emit(
                    last_line,
                    "RETURN",
                    f"{finished_lbl}.",
                    self.globals,
                    flow_phase="TERMINATE",
                    flow_badge="END",
                    jump_summary=f"{finished_lbl} -> End of trace",
                    whats_happening="Program Execution Complete",
                    beginner_note=(
                        "All statements in `main()` finished executing cleanly."
                        if "main" in self.called_fn_names
                        else "Script finished executing all reachable top-level statements cleanly."
                    ),
                    whats_not_happening="No more instructions remain to execute.",
                    call_frames=[{"depth": 0, "label": finished_lbl, "state": "returning"}],
                )
        except _SimulationLimitReached:
            return
        except _SimUnsupportedError as err:
            self.partial_trace = True
            err_line = err.line or (self.steps[-1]["line_number"] if self.steps else 1)
            self._emit(
                err_line,
                "STEP_ERROR",
                err.message,
                self.globals,
                flow_phase="TERMINATE",
                flow_badge="PARTIAL",
                timeline_tag="Partial Trace",
                timeline_detail=err.title,
                jump_summary=f"Stopped at Line {err_line} ({err.title})",
                whats_happening=err.title,
                beginner_note=err.message,
                whats_not_happening="Remaining lines were not traced because this construct is outside bounded static simulation.",
                step_error=err.to_dict(),
            )
        except _SimStaticError as err:
            self.has_runtime_error = True
            err_line = err.line or (self.steps[-1]["line_number"] if self.steps else 1)
            self._emit(
                err_line,
                "STEP_ERROR",
                err.message,
                self.globals,
                flow_phase="TERMINATE",
                flow_badge="ERR",
                jump_summary=f"Stopped at Line {err_line} due to {err.title}",
                whats_happening=err.title,
                beginner_note=err.message,
                whats_not_happening="Subsequent lines do not execute after an error.",
                step_error=err.to_dict(),
            )
        except ValueError as err:
            self.partial_trace = True
            err_line = self.steps[-1]["line_number"] if self.steps else 1
            msg = str(err).replace("`", "")
            self._emit(
                err_line,
                "STEP_ERROR",
                msg,
                self.globals,
                flow_phase="TERMINATE",
                flow_badge="PARTIAL",
                timeline_tag="Partial Trace",
                timeline_detail="Partial Trace",
                jump_summary=f"Stopped at Line {err_line} (Partial Trace)",
                whats_happening="Partial Trace",
                beginner_note=msg,
                whats_not_happening="Remaining lines were not traced after an unsupported expression.",
                step_error={
                    "title": "Partial Trace",
                    "message": msg,
                    "fix_hint": "Simplify this expression to core Python constructs for full tracing.",
                },
            )


def _simulate_multilang_cst(
    source_code: str,
    language: str,
    stdin_input: str = "",
) -> dict[str, Any]:
    """Generate deterministic line-anchored trace steps for non-Python CST languages."""
    report = extract_multilang_evidence(source_code, language=language)
    if report["status"] != "ok":
        return {
            "status": "error",
            "language": language,
            "message": report["message"],
            "line": report["line"],
            "final_output": "",
            "total_steps": 0,
            "truncated": False,
            "incomplete_output": False,
            "partial_trace": False,
            "needs_input": False,
            "input_prompts": [],
            "stdin_used": stdin_input,
            "errors_and_hints": [],
            "steps": [],
            "code_structure_report": None,
        }

    lines = source_code.splitlines()
    evidence = report["evidence"]
    structure_report = _build_multilang_structure_report(source_code, language, evidence)
    steps: list[dict[str, Any]] = []
    stdout_chunks: list[str] = []
    errors_and_hints: list[dict[str, Any]] = []
    input_prompts: list[str] = []
    needs_input = False
    truncated = False
    incomplete_output = False
    partial_trace = False
    main_return_line: int | None = None
    last_exec_line = 1
    internal_ops = 0

    def bump_op() -> None:
        nonlocal truncated, incomplete_output, internal_ops
        internal_ops += 1
        if internal_ops >= MAX_INTERNAL_OPS:
            incomplete_output = True
            truncated = True
            raise _SimulationLimitReached()

    def add_step(
        line_no: int,
        ptype: str,
        explanation: str,
        variables: dict[str, str],
        call_stack: list[str],
        ll_nodes: list[dict[str, Any]],
        *,
        end_line: int | None = None,
        flow_phase: str,
        flow_badge: str,
        jump_summary: str,
        whats_happening: str | None = None,
        beginner_note: str | None = None,
        whats_not_happening: str = "Execution moves to the next statement in order.",
        changed_variables: list[str] | None = None,
        loop_state: dict[str, Any] | None = None,
        step_error: dict[str, Any] | None = None,
        condition_expression: str | None = None,
        condition_result: str | None = None,
        call_frames: list[dict[str, Any]] | None = None,
        timeline_tag: str | None = None,
        timeline_detail: str | None = None,
    ) -> None:
        nonlocal truncated
        if step_error is not None:
            clean_err = dict(step_error)
            if "message" in clean_err and isinstance(clean_err["message"], str):
                clean_err["message"] = clean_err["message"].replace("`", "")
            if "fix_hint" in clean_err and isinstance(clean_err["fix_hint"], str):
                clean_err["fix_hint"] = clean_err["fix_hint"].replace("`", "")
            errors_and_hints.append({"line_number": max(1, min(line_no, max(len(lines), 1))), **clean_err})
            step_error = clean_err
        if len(steps) >= MAX_SIMULATION_STEPS:
            truncated = True
            return
        label, color = _PROCESS_META[ptype]
        tl_tag, tl_detail = _derive_timeline_fields(
            process_type=ptype,
            flow_phase=flow_phase,
            flow_badge=flow_badge,
            changed_variables=changed_variables,
            jump_summary=jump_summary,
            whats_happening=whats_happening or explanation,
            condition_expression=condition_expression,
            timeline_tag=timeline_tag,
            timeline_detail=timeline_detail,
        )
        max_ln = max(len(lines), 1)
        start_ln_val = max(1, min(line_no, max_ln))
        end_ln_val = max(start_ln_val, min(end_line or start_ln_val, max_ln))
        steps.append(
            {
                "step_number": len(steps) + 1,
                "line_number": start_ln_val,
                "end_line": end_ln_val,
                "next_line_number": None,
                "process_type": ptype,
                "process_label": label,
                "color_token": color,
                "flow_phase": flow_phase,
                "flow_badge": flow_badge,
                "timeline_tag": tl_tag,
                "timeline_detail": tl_detail,
                "condition_expression": condition_expression,
                "condition_result": condition_result,
                "jump_summary": jump_summary,
                "explanation": explanation,
                "whats_happening": whats_happening or explanation,
                "beginner_note": beginner_note or explanation,
                "whats_not_happening": whats_not_happening,
                "changed_variables": list(changed_variables or []),
                "loop_state": loop_state,
                "step_error": step_error,
                "variables": dict(variables),
                "call_stack": list(call_stack),
                "call_frames": (
                    [dict(f) for f in call_frames]
                    if call_frames is not None
                    else _derive_default_call_frames(call_stack, loop_state=loop_state)
                ),
                "linked_list_nodes": [dict(n, pointers=list(n["pointers"])) for n in ll_nodes],
                "stdout_snapshot": "".join(stdout_chunks),
            }
        )

    funcs = evidence.get("functions", [])
    traversals = evidence.get("linked_list_traversal", [])
    loops = evidence.get("loops", [])

    main_fn = next((f for f in funcs if f["name"] == "main"), None)
    entry_fn = main_fn or (funcs[0] if funcs else None)
    func_name = entry_fn["name"] if entry_fn else "main"
    func_line = entry_fn["start_line"] if entry_fn else 1
    func_end = entry_fn["end_line"] if entry_fn else len(lines)

    if traversals:
        if funcs:
            add_step(
                funcs[0]["start_line"],
                "FUNCTION_DEF",
                f"Defined `{funcs[0]['name']}` in {language}.",
                {},
                ["<program>"],
                [],
                flow_phase="INITIALIZE",
                flow_badge="START",
                jump_summary=f"Registered {funcs[0]['name']} at Line {funcs[0]['start_line']}",
                whats_happening=f"Defining {funcs[0]['name']}()",
                whats_not_happening=f"{funcs[0]['name']}() does not execute until called.",
            )
        trav = traversals[0]
        ptr = trav["pointer_variable"]
        next_attr = trav["next_attribute"]
        cond_text = trav.get("condition_text", f"{ptr}.{next_attr}")
        start_ln = trav["start_line"]
        end_ln = trav["end_line"]
        call_stack = ["<program>", f"{func_name}(head=Node(10))"]

        null_tok = {"c": "NULL", "cpp": "nullptr", "go": "nil", "rust": "None"}.get(language, "null")
        nodes_at_10 = [
            {"id": "n1", "value": "10", "pointers": ["head", ptr]},
            {"id": "n2", "value": "20", "pointers": []},
            {"id": "null", "value": null_tok, "pointers": []},
        ]
        nodes_at_20 = [
            {"id": "n1", "value": "10", "pointers": ["head"]},
            {"id": "n2", "value": "20", "pointers": [ptr]},
            {"id": "null", "value": null_tok, "pointers": []},
        ]

        init_line = max(func_line + 1, start_ln - 1)
        variables = {"head": "Node(10)", ptr: "Node(10)"}
        add_step(
            func_line,
            "FUNCTION_CALL",
            f"Invoked `{func_name}` with sample list [10] -> [20] -> {null_tok}.",
            {"head": "Node(10)"},
            call_stack,
            [{"id": "n1", "value": "10", "pointers": ["head"]}, {"id": "n2", "value": "20", "pointers": []}, {"id": "null", "value": null_tok, "pointers": []}],
            flow_phase="FUNCTION_CALL",
            flow_badge="CALL",
            jump_summary=f"Entering {func_name}(head=Node(10)) at Line {func_line} -> Line {init_line}",
            whats_happening=f"Calling {func_name}(head)",
            whats_not_happening="Traversal loop has not checked any nodes yet.",
            changed_variables=["head"],
        )
        add_step(
            init_line,
            "VARIABLE_ASSIGN",
            f"Initialized `{ptr} = head` pointing to `Node(10)`.",
            variables,
            call_stack,
            nodes_at_10,
            flow_phase="INITIALIZE",
            flow_badge="INIT",
            jump_summary=f"Initialized {ptr} = head at Line {init_line} -> Checking loop at Line {start_ln}",
            whats_happening=f"Initializing Pointer {ptr}",
            whats_not_happening="head stays anchored at the first node while temp moves.",
            changed_variables=[ptr],
        )
        print_line = next(
            (ln for ln in range(start_ln, end_ln + 1) if re.search(r"\b(printf|cout|println|console\.log)\b", lines[ln - 1])),
            min(start_ln + 1, end_ln),
        )
        advance_line = next(
            (ln for ln in range(start_ln, end_ln + 1) if re.search(rf"\b{re.escape(ptr)}\s*=", lines[ln - 1])),
            max(start_ln, end_ln - 1),
        )

        add_step(
            start_ln,
            "CONDITION_TRUE",
            f"Condition `{cond_text}` evaluated to `True` (`{ptr}.{next_attr}` is `Node(20)`).",
            variables,
            call_stack,
            nodes_at_10,
            flow_phase="CONDITION_EVAL",
            flow_badge="COND",
            condition_expression=cond_text,
            condition_result="TRUE",
            jump_summary=f"Condition True -> Entering loop body at Line {print_line}",
            whats_happening=f"Checking `{cond_text}`",
            whats_not_happening="Loop does not exit because the next pointer is non-null.",
            loop_state={"iteration": 1, "condition": cond_text, "status": "entering_body"},
        )

        stdout_chunks.append("10\n")
        add_step(
            print_line,
            "CONSOLE_OUTPUT",
            f"Output value `10` from current node `{ptr}`.",
            variables,
            call_stack,
            nodes_at_10,
            flow_phase="BODY_EXECUTE",
            flow_badge="PRINT",
            jump_summary=f"Printed 10 at Line {print_line} -> Advancing pointer at Line {advance_line}",
            whats_happening=f"Printing {ptr} Data (10)",
            whats_not_happening="Pointer has not moved to Node(20) yet.",
            loop_state={"iteration": 1, "condition": cond_text, "status": "running_body"},
        )

        if trav.get("advances_pointer"):
            variables = {"head": "Node(10)", ptr: "Node(20)"}
            add_step(
                advance_line,
                "POINTER_ADVANCE",
                f"Advanced `{ptr}` to `Node(20)` via `{next_attr}`.",
                variables,
                call_stack,
                nodes_at_20,
                flow_phase="BODY_EXECUTE",
                flow_badge="PTR",
                jump_summary=f"Advanced {ptr} -> Node(20) at Line {advance_line}",
                whats_happening=f"Advancing {ptr} to Node(20)",
                whats_not_happening="Node(20) has not been printed yet.",
                changed_variables=[ptr],
                loop_state={"iteration": 1, "condition": cond_text, "status": "running_body"},
            )
            add_step(
                advance_line,
                "LOOP_ITERATION",
                f"End of loop body at line {advance_line}; looping back to condition at line {start_ln}.",
                variables,
                call_stack,
                nodes_at_20,
                flow_phase="LOOP_BACK",
                flow_badge="BACK",
                jump_summary=f"End of loop body at Line {advance_line} -> Looping back to condition at Line {start_ln}",
                whats_happening=f"Looping Back to Line {start_ln}",
                whats_not_happening="Loop exits only after re-testing the condition.",
                loop_state={"iteration": 1, "condition": cond_text, "status": "looping_back"},
            )

        add_step(
            start_ln,
            "CONDITION_FALSE",
            f"Condition `{cond_text}` evaluated to `False` at tail `Node(20)` (`{next_attr}` is `{null_tok}`).",
            variables,
            call_stack,
            nodes_at_20,
            flow_phase="CONDITION_EVAL",
            flow_badge="COND",
            condition_expression=cond_text,
            condition_result="FALSE",
            jump_summary=f"Condition False -> Exiting loop to Line {end_ln}",
            whats_happening=f"Loop Condition `{cond_text}` is False",
            whats_not_happening="Loop body is skipped on the tail node, leaving 20 unprinted.",
            loop_state={"iteration": 2, "condition": cond_text, "status": "exiting"},
        )
        add_step(
            end_ln,
            "RETURN",
            f"Exited `{func_name}` leaving tail node `20` unprinted.",
            variables,
            call_stack,
            nodes_at_20,
            flow_phase="TERMINATE",
            flow_badge="END",
            jump_summary=f"Completed {func_name} at Line {end_ln} -> End of trace",
            whats_happening="Program Execution Complete",
            whats_not_happening="Tail node data was never printed because the loop stopped at `.next`.",
        )
    else:
        # Complete beginner-friendly line-by-line sequential, OOP, bounded-loop, and recursive CST tracer.
        user_funcs: dict[str, dict[str, Any]] = {}
        for fn in funcs:
            hdr = lines[fn["start_line"] - 1] if 1 <= fn["start_line"] <= len(lines) else ""
            fn_entry = {
                "name": fn["name"],
                "qualified_name": fn.get("qualified_name") or fn["name"],
                "class_name": fn.get("class_name"),
                "is_override": bool(fn.get("is_override")),
                "params": _parse_func_params(hdr, language),
                "start_line": fn["start_line"],
                "end_line": fn["end_line"],
            }
            # Preserve first free function or main/entry while avoiding overriding distinct classes blindly
            if fn["name"] not in user_funcs or fn_entry["class_name"] is None:
                user_funcs[fn["name"]] = fn_entry

        def _scan_brace_end(start_ln_1: int) -> int:
            return find_matching_brace(start_ln_1, len(lines))

        def find_matching_brace(start_ln_idx: int, max_ln: int) -> int:
            depth = 0
            opened = False
            for j in range(start_ln_idx, max_ln + 1):
                txt = lines[j - 1]
                quote: str | None = None
                escaped = False
                i = 0
                n = len(txt)
                while i < n:
                    ch = txt[i]
                    if escaped:
                        escaped = False
                        i += 1
                        continue
                    if ch == "\\" and quote is not None:
                        escaped = True
                        i += 1
                        continue
                    if quote is None and ch == "/" and i + 1 < n and txt[i + 1] == "/":
                        break
                    if ch in ('"', "'", "`"):
                        if quote is None:
                            quote = ch
                        elif quote == ch:
                            quote = None
                        i += 1
                        continue
                    if quote is None:
                        if ch == "{":
                            depth += 1
                            opened = True
                        elif ch == "}":
                            if opened:
                                depth -= 1
                                if depth <= 0:
                                    return j
                    i += 1
            return start_ln_idx

        class_registry: dict[str, dict[str, Any]] = {}
        class_hdr_re = re.compile(
            r"^\s*(?:public\s+|private\s+|abstract\s+|export\s+)?(?:class|struct)\s+([A-Za-z_]\w*)(?:\s+(?:extends|:)\s+(?:public\s+|private\s+|protected\s+)?([A-Za-z_]\w*))?"
        )
        fn_span_set: list[tuple[int, int]] = [(f["start_line"], f["end_line"]) for f in funcs]
        for idx_c, raw_c in enumerate(lines, start=1):
            cm = class_hdr_re.match(raw_c)
            if not cm:
                continue
            cname, parent_name = cm.group(1), cm.group(2)
            c_end = _scan_brace_end(idx_c)
            c_methods: dict[str, dict[str, Any]] = {}
            for fn in funcs:
                if fn.get("class_name") == cname or (idx_c < fn["start_line"] <= c_end and not fn.get("class_name")):
                    hdr = lines[fn["start_line"] - 1] if 1 <= fn["start_line"] <= len(lines) else ""
                    c_methods[fn["name"]] = {
                        "name": fn["name"],
                        "qualified_name": f"{cname}.{fn['name']}",
                        "class_name": cname,
                        "is_override": bool(fn.get("is_override")),
                        "params": _parse_func_params(hdr, language),
                        "start_line": fn["start_line"],
                        "end_line": fn["end_line"],
                    }
            c_fields: list[tuple[str, str | None]] = []
            for f_ln in range(idx_c + 1, c_end):
                if any(s <= f_ln <= e for s, e in fn_span_set):
                    continue
                f_str = lines[f_ln - 1].strip()
                if not f_str or f_str.startswith(("//", "/*", "*", "@")) or "(" in f_str.split("=", 1)[0]:
                    continue
                fd_m = _DECL_STMT_RE.match(f_str)
                if fd_m:
                    c_fields.extend(_parse_c_style_decl_items(fd_m.group(1)))
            class_registry[cname] = {
                "name": cname,
                "parent": parent_name,
                "start_line": idx_c,
                "end_line": c_end,
                "fields": c_fields,
                "methods": c_methods,
            }

        def resolve_class_fields(cls_name: str) -> dict[str, Any]:
            chain_cls: list[str] = []
            seen_cls: set[str] = set()
            cur_cls: str | None = cls_name
            while cur_cls and cur_cls in class_registry and cur_cls not in seen_cls:
                seen_cls.add(cur_cls)
                chain_cls.append(cur_cls)
                cur_cls = class_registry[cur_cls].get("parent")
            fields: dict[str, Any] = {}
            for cname_anc in reversed(chain_cls):
                for fname, frhs in class_registry[cname_anc]["fields"]:
                    if frhs is None:
                        fields[fname] = _MissingValue((fname,), reason="uninitialized")
                    else:
                        ev_f = _SafeExprEvaluator(fields, set(), set(), integer_div=integer_div)
                        fields[fname] = ev_f.eval(frhs)
            return fields

        def resolve_class_method(start_cls: str | None, method_name: str) -> tuple[str | None, dict[str, Any] | None]:
            seen_cls: set[str] = set()
            cur_cls = start_cls
            while cur_cls and cur_cls in class_registry and cur_cls not in seen_cls:
                seen_cls.add(cur_cls)
                methods_map = class_registry[cur_cls]["methods"]
                if method_name in methods_map:
                    return cur_cls, methods_map[method_name]
                cur_cls = class_registry[cur_cls].get("parent")
            return None, None

        stdin_tokens = stdin_input.split() if stdin_input else []
        stdin_cursor = 0
        call_stack: list[str] = ["<program>"]
        cst_frames: list[dict[str, Any]] = []
        active_fn_names: list[str] = []
        integer_div = language in {"c", "cpp", "java", "go", "rust"}

        def snapshot_vars(
            cur_env: dict[str, Any],
            cur_uninit: set[str],
            cur_await: set[str],
        ) -> dict[str, str]:
            snap: dict[str, str] = {}
            all_names = list(dict.fromkeys(list(cur_env.keys()) + list(cur_uninit) + list(cur_await)))
            for k in all_names:
                if k in {"this", "self"}:
                    continue
                if k in cur_await:
                    snap[k] = "awaiting_input"
                elif k in cur_uninit:
                    snap[k] = "uninitialized"
                else:
                    snap[k] = _format_display_value(cur_env[k], for_var=True)
            return snap

        def snapshot_frames(
            loop_state: dict[str, Any] | None = None,
            waiting_label: str | None = None,
        ) -> list[dict[str, Any]]:
            if not cst_frames:
                frames = _derive_default_call_frames(call_stack, loop_state=loop_state)
            else:
                frames = []
                last_idx = len(cst_frames) - 1
                for i, fr in enumerate(cst_frames):
                    frames.append(
                        {
                            "depth": i,
                            "label": fr["label"],
                            "state": (
                                "waiting"
                                if (i < last_idx or loop_state is not None or waiting_label is not None)
                                else fr["state"]
                            ),
                        }
                    )
                if loop_state is not None:
                    it_num = loop_state.get("iteration", 1)
                    cond = loop_state.get("condition", "loop")
                    frames.append(
                        {
                            "depth": len(frames),
                            "label": f"loop iter {it_num}: {cond}",
                            "state": "active",
                        }
                    )
            if waiting_label:
                frames.append(
                    {
                        "depth": len(frames),
                        "label": waiting_label,
                        "state": "active",
                    }
                )
            return frames

        # 1. Preprocessor / import directives
        header_re = re.compile(r"^\s*(?:#\s*(?:include|define|pragma)\b|import\b|using\b|package\b|use\b)")
        for idx, raw_line in enumerate(lines, start=1):
            if header_re.match(raw_line):
                stripped = raw_line.strip()
                frame_lbl, whats_h, lib_desc = _format_import_telemetry(raw_line, language)
                tag_lbl = "Include" if stripped.startswith("#") else ("Use" if language == "rust" else "Import")
                add_step(
                    idx,
                    "PREPROCESSOR",
                    f"Loaded `{stripped}`.",
                    {},
                    call_stack,
                    [],
                    flow_phase="INITIALIZE",
                    flow_badge="INC" if stripped.startswith("#") else "IMP",
                    timeline_tag=tag_lbl,
                    timeline_detail=frame_lbl,
                    jump_summary=f"{frame_lbl} at Line {idx}",
                    whats_happening=whats_h,
                    beginner_note=lib_desc,
                    whats_not_happening="Only loads library declarations — nothing prints or executes yet.",
                    call_frames=[{"depth": 0, "label": frame_lbl, "state": "active"}],
                )

        # Helper functions defined in file (not executed until called)
        for fn in funcs:
            if main_fn and fn["start_line"] == main_fn["start_line"]:
                continue
            if entry_fn and not main_fn and fn["start_line"] == entry_fn["start_line"]:
                continue
            add_step(
                fn["start_line"],
                "FUNCTION_DEF",
                f"Defined function `{fn['name']}()`.",
                {},
                call_stack,
                [],
                flow_phase="INITIALIZE",
                flow_badge="START",
                jump_summary=f"Registered `{fn['name']}()` at Line {fn['start_line']}",
                whats_happening=f"Defining Function `{fn['name']}()`",
                beginner_note=f"Registers `{fn['name']}()` in memory so it can be called later.",
                whats_not_happening=f"`{fn['name']}()` is defined here and does NOT execute until called.",
                call_frames=[{"depth": 0, "label": f"define {fn['name']}()", "state": "active"}],
            )

        assign_re = re.compile(
            r"^\s*(?:const\s+|let(?:\s+mut)?\s+|var\s+|auto\s+|int\s+|long\s+|float\s+|double\s+|char\s*\*?\s*|bool\s+|string\s+|String\s+|size_t\s+)?([A-Za-z_]\w*)\s*(?::=|=)\s*(.+?)\s*;?\s*$"
        )
        aug_re = re.compile(r"^\s*([A-Za-z_]\w*)\s*(\+=|-=|\*=|/=)\s*(.+?)\s*;?\s*$")
        inc_dec_re = re.compile(r"^\s*(?:([A-Za-z_]\w*)\s*(\+\+|--)|(\+\+|--)\s*([A-Za-z_]\w*))\s*;?\s*$")
        if_re = re.compile(r"^\s*(?:else\s+)?if\s*\((.+)\)\s*\{?\s*$|^\s*(?:else\s+)?if\s+(.+?)\s*\{\s*$")
        for_c_re = re.compile(
            r"^\s*for\s*\(\s*([^;]*);\s*([^;]*);\s*([^)]*)\)\s*\{?\s*$"
            r"|^\s*for\s+([^;]+);\s*([^;]+);\s*([^\{]+?)\s*\{\s*$"
        )
        while_re = re.compile(r"^\s*while\s*\((.+)\)\s*\{?\s*$")
        ret_re = re.compile(r"^\s*return(?:\s+(.*?))?\s*;?\s*$")

        def eval_decl_rhs(
            rhs_text: str,
            ln: int,
            cur_env: dict[str, Any],
            cur_uninit: set[str],
            cur_await: set[str],
        ) -> Any:
            """Evaluate scalar or multi-language array/slice/vector initializer RHS."""
            rhs = rhs_text.strip().rstrip(";").strip()
            # C++ std::vector / Java / Go / Rust array & list literals:
            # `{5, 3}`, `new int[]{5, 3}`, `[]int{5, 3}`, `[5]int{5, 3}`, `vec![5, 3]`
            brace_body: str | None = None
            if rhs.startswith("{") and rhs.endswith("}"):
                brace_body = rhs[1:-1]
            else:
                lit_m = re.match(
                    r"^(?:new\s+[A-Za-z_]\w*(?:\s*\[\s*\])+|(?:\[\s*[^\]]*\])?[A-Za-z_]\w*)\s*\{(.*)\}$",
                    rhs,
                )
                if lit_m:
                    brace_body = lit_m.group(1)
            if brace_body is not None:
                parts = _split_top_level_args(brace_body)
                return [eval_decl_rhs(p, ln, cur_env, cur_uninit, cur_await) for p in parts]

            vec_m = re.match(r"^(?:vec!)?\[(.*)\]$", rhs)
            if vec_m:
                inner = vec_m.group(1).strip()
                if rhs.startswith("vec!") and ";" in inner:
                    val_expr, cnt_expr = inner.split(";", 1)
                    fill_v, _ = eval_with_user_calls(val_expr.strip(), ln, cur_env, cur_uninit, cur_await)
                    cnt_v, _ = eval_with_user_calls(cnt_expr.strip(), ln, cur_env, cur_uninit, cur_await)
                    cnt_int = max(0, min(200, int(cnt_v))) if isinstance(cnt_v, int) else 0
                    return [fill_v for _ in range(cnt_int)]
                parts = _split_top_level_args(inner)
                return [eval_with_user_calls(p, ln, cur_env, cur_uninit, cur_await)[0] for p in parts]

            # Java `new int[n]` / `new int[r][c]`
            jnew_m = re.match(r"^new\s+[A-Za-z_]\w*((?:\s*\[[^\]]+\])+)$", rhs)
            if jnew_m:
                dim_exprs = re.findall(r"\[([^\]]+)\]", jnew_m.group(1))
                dims = [
                    max(0, min(200, int(eval_with_user_calls(d, ln, cur_env, cur_uninit, cur_await)[0])))
                    for d in dim_exprs
                ]
                if len(dims) == 1:
                    return [0 for _ in range(dims[0])]
                if len(dims) >= 2:
                    return [[0 for _ in range(dims[1])] for _ in range(dims[0])]

            # Go `make([]int, n)`
            go_make_m = re.match(r"^make\s*\(\s*\[\s*\][A-Za-z_]\w*\s*,\s*(.+)\)$", rhs)
            if go_make_m:
                cnt_v, _ = eval_with_user_calls(_split_top_level_args(go_make_m.group(1))[0], ln, cur_env, cur_uninit, cur_await)
                cnt_int = max(0, min(200, int(cnt_v))) if isinstance(cnt_v, int) else 0
                return [0 for _ in range(cnt_int)]

            # JS / TS `Array(n).fill(0)` / `new Array(n).fill(0)`
            js_arr_m = re.match(r"^(?:new\s+)?Array\s*\(([^)]+)\)\s*\.fill\s*\(([^)]+)\)$", rhs)
            if js_arr_m:
                cnt_v, _ = eval_with_user_calls(js_arr_m.group(1), ln, cur_env, cur_uninit, cur_await)
                fill_v, _ = eval_with_user_calls(js_arr_m.group(2), ln, cur_env, cur_uninit, cur_await)
                cnt_int = max(0, min(200, int(cnt_v))) if isinstance(cnt_v, int) else 0
                return [fill_v for _ in range(cnt_int)]

            val, _ = eval_with_user_calls(rhs, ln, cur_env, cur_uninit, cur_await)
            return val

        def extract_subscript_lhs(text: str) -> tuple[str, list[str]] | None:
            """Parse `arr[j]` or `dp[i][j]` into (var_name, [idx_expr1, ...])."""
            m_base = re.match(r"^\s*([A-Za-z_]\w*)\s*(\[.*)$", text.strip())
            if not m_base:
                return None
            base_name = m_base.group(1)
            rest = m_base.group(2).strip()
            indices: list[str] = []
            pos = 0
            while pos < len(rest):
                if rest[pos] != "[":
                    return None
                depth = 0
                start = pos + 1
                found_end = -1
                for j in range(pos, len(rest)):
                    if rest[j] == "[":
                        depth += 1
                    elif rest[j] == "]":
                        depth -= 1
                        if depth == 0:
                            found_end = j
                            break
                if found_end == -1:
                    return None
                indices.append(rest[start:found_end].strip())
                pos = found_end + 1
                while pos < len(rest) and rest[pos].isspace():
                    pos += 1
            return (base_name, indices) if indices else None

        def find_user_call(expr_text: str) -> tuple[str, str, int, int] | None:
            """Locate a call `fn_name(args)` inside expr_text for any defined user_func."""
            if not user_funcs:
                return None
            pattern = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
            for match in pattern.finditer(expr_text):
                fname = match.group(1)
                if fname not in user_funcs:
                    continue
                open_paren = match.end() - 1
                depth = 0
                quote: str | None = None
                escaped = False
                for pos in range(open_paren, len(expr_text)):
                    ch = expr_text[pos]
                    if escaped:
                        escaped = False
                        continue
                    if ch == "\\" and quote is not None:
                        escaped = True
                        continue
                    if ch in ('"', "'", "`"):
                        if quote is None:
                            quote = ch
                        elif quote == ch:
                            quote = None
                        continue
                    if quote is not None:
                        continue
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            return fname, expr_text[open_paren + 1 : pos], match.start(), pos + 1
            return None

        def eval_with_user_calls(
            expr_text: str,
            ln: int,
            cur_env: dict[str, Any],
            cur_uninit: set[str],
            cur_await: set[str],
            *,
            last_cond_eval: str | None = None,
            is_return_stmt: bool = False,
        ) -> tuple[Any, bool]:
            """Evaluate expr_text, expanding/unwinding any calls to user-defined functions."""
            ev = _SafeExprEvaluator(cur_env, cur_uninit, cur_await, integer_div=integer_div)
            call_info = find_user_call(expr_text)
            if call_info is None:
                return ev.eval(expr_text), False

            fname, raw_args, call_start, call_end = call_info
            arg_exprs = _split_top_level_args(raw_args)
            arg_vals = [eval_with_user_calls(a, ln, cur_env, cur_uninit, cur_await)[0] for a in arg_exprs]
            sub_call_str = f"{fname}({', '.join(str(v) for v in arg_vals)})"

            prefix = expr_text[:call_start].strip()
            suffix = expr_text[call_end:].strip()

            # Check binary expression on a recursive call (`k + sum(k - 1)` or `n * fact(n - 1)`)
            bin_match = re.match(r"^(.*?)\s*([+\-*/%])\s*$", prefix) if prefix and not suffix else None
            if bin_match and cst_frames:
                left_expr = bin_match.group(1).strip()
                op_sym = bin_match.group(2)
                left_val = ev.eval(left_expr)
                active_fr = cst_frames[-1]
                curr_call = active_fr["call_expr"]
                active_fr["label"] = f"{curr_call} = {left_val} {op_sym} {sub_call_str}"
                active_fr["state"] = "active"
                exp_note = (
                    f"`{last_cond_eval}` is `true`. To return `{expr_text}`, `{curr_call}` first needs the result of `{sub_call_str}`, so it calls itself."
                    if last_cond_eval
                    else f"To return `{expr_text}`, `{curr_call}` first needs the result of `{sub_call_str}`, so it calls itself."
                )
                add_step(
                    ln,
                    "FUNCTION_CALL",
                    f"Expanding `{active_fr['label']}`.",
                    snapshot_vars(cur_env, cur_uninit, cur_await),
                    call_stack,
                    [],
                    flow_phase="RECURSIVE_CALL",
                    flow_badge="RECUR",
                    jump_summary=f"Expanding `{active_fr['label']}`",
                    whats_happening=f"Expanding `{curr_call}`",
                    beginner_note=exp_note,
                    whats_not_happening=f"`{curr_call}` waits until `{sub_call_str}` finishes and returns.",
                    call_frames=snapshot_frames(),
                )
                child_val = exec_user_function(fname, arg_vals, call_line=ln)
                combined_ev = _SafeExprEvaluator({"__lhs": left_val, "__rhs": child_val}, set(), set(), integer_div=integer_div)
                total_val = combined_ev.eval(f"__lhs {op_sym} __rhs")

                if is_return_stmt and cst_frames:
                    active_fr["label"] = f"{curr_call} = {left_val} {op_sym} {child_val} = {total_val}"
                    active_fr["state"] = "returning"
                    add_step(
                        ln,
                        "RETURN",
                        f"Unwinding `{active_fr['label']}`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        flow_phase="RETURN",
                        flow_badge="RET",
                        jump_summary=f"`{curr_call}` returns `{total_val}`",
                        whats_happening=f"Returning `{total_val}` from `{curr_call}`",
                        beginner_note=f"`{curr_call}` gets `{child_val}` back, and returns `{left_val} {op_sym} {child_val}`, which is `{total_val}`.",
                        whats_not_happening=f"`{sub_call_str}` has finished and is removed from the active call stack.",
                        call_frames=snapshot_frames(),
                    )
                    return total_val, True
                return total_val, False

            # Direct standalone user call (`sum(3)`) or compound expression
            ret_val = exec_user_function(fname, arg_vals, call_line=ln)
            if not prefix and not suffix:
                return ret_val, False
            rebuilt = f"{prefix} {ret_val} {suffix}".strip()
            return eval_with_user_calls(rebuilt, ln, cur_env, cur_uninit, cur_await, last_cond_eval=last_cond_eval, is_return_stmt=is_return_stmt)

        def exec_oop_method(
            obj_ref: _CstObjectRef,
            resolved_cls: str,
            fn_info: dict[str, Any],
            arg_vals: list[Any],
            call_line: int,
            is_override: bool,
        ) -> Any:
            method_name = fn_info["name"]
            qualified_name = f"{resolved_cls}.{method_name}"
            is_recursive = qualified_name in active_fn_names
            if is_recursive and active_fn_names.count(qualified_name) >= MAX_RECURSION_TRACE_DEPTH:
                raise _SimStaticError(
                    "Recursion Depth Cap Reached",
                    f"Recursive calls to `{qualified_name}()` exceeded maximum trace depth of {MAX_RECURSION_TRACE_DEPTH}.",
                    "Ensure the recursive call approaches the base/halting condition.",
                    line=call_line,
                )

            fn_env: dict[str, Any] = {"this": obj_ref, "self": obj_ref}
            fn_uninit: set[str] = set()
            fn_await: set[str] = set()
            for fk, fv in obj_ref.fields.items():
                if isinstance(fv, _MissingValue):
                    fn_uninit.add(fk)
                else:
                    fn_env[fk] = fv
            for idx_p, pname in enumerate(fn_info["params"]):
                if idx_p < len(arg_vals):
                    fn_env[pname] = arg_vals[idx_p]
                    fn_uninit.discard(pname)

            arg_disp = ", ".join(_format_display_value(v) for v in arg_vals)
            call_expr = f"{qualified_name}({arg_disp})"
            call_stack.append(call_expr)
            active_fn_names.append(qualified_name)
            cst_frames.append(
                {
                    "name": qualified_name,
                    "param_names": list(fn_info["params"]),
                    "call_expr": call_expr,
                    "label": call_expr,
                    "state": "active",
                }
            )
            decl_cls = obj_ref.declared_class
            base_method_cls = decl_cls if is_override and decl_cls and decl_cls != resolved_cls else class_registry.get(resolved_cls, {}).get("parent")
            if is_override and base_method_cls:
                b_note = f"Dynamic dispatch resolves runtime type `{resolved_cls}`, overriding `{base_method_cls}.{method_name}()`."
            else:
                b_note = f"Entered `{call_expr}` on `{obj_ref.runtime_class}` with its object fields in scope."
            add_step(
                fn_info["start_line"],
                "FUNCTION_CALL",
                f"Entered `{call_expr}` from line {call_line}.",
                snapshot_vars(fn_env, fn_uninit, fn_await),
                call_stack,
                [],
                flow_phase="FUNCTION_CALL",
                flow_badge="OVERRIDE" if is_override else "CALL",
                timeline_tag="Override" if is_override else "Call",
                timeline_detail=f"{qualified_name}()",
                jump_summary=f"Line {call_line} -> Dispatching `{call_expr}`",
                whats_happening=f"{'Polymorphic Dispatch: ' if is_override else 'Calling '}`{call_expr}`",
                beginner_note=b_note,
                whats_not_happening=(
                    f"Base `{base_method_cls}.{method_name}()` is overridden and does not execute."
                    if is_override and base_method_cls
                    else "Caller frame stays paused until this method finishes."
                ),
                changed_variables=list(fn_info["params"]),
                call_frames=snapshot_frames(),
            )
            ret_val: Any = None
            try:
                _, ret_val = exec_range(
                    fn_info["start_line"] + 1,
                    fn_info["end_line"],
                    fn_env,
                    fn_uninit,
                    fn_await,
                    method_name,
                    fn_info["params"],
                    owner_obj=obj_ref,
                    owner_cls=resolved_cls,
                )
            finally:
                for fk in list(obj_ref.fields.keys()):
                    if fk in fn_env:
                        obj_ref.fields[fk] = fn_env[fk]
                cst_frames.pop()
                active_fn_names.pop()
                call_stack.pop()
            return ret_val

        def exec_user_function(target_name: str, arg_vals: list[Any], call_line: int) -> Any:
            fn_info = user_funcs[target_name]
            is_recursive = target_name in active_fn_names
            if is_recursive and active_fn_names.count(target_name) >= MAX_RECURSION_TRACE_DEPTH:
                raise _SimStaticError(
                    "Recursion Depth Cap Reached",
                    f"Recursive calls to `{target_name}()` exceeded maximum trace depth of {MAX_RECURSION_TRACE_DEPTH}.",
                    "Ensure the recursive call approaches the base/halting condition.",
                    line=call_line,
                )

            fn_env: dict[str, Any] = {}
            fn_uninit: set[str] = set()
            fn_await: set[str] = set()
            for idx_p, pname in enumerate(fn_info["params"]):
                if idx_p < len(arg_vals):
                    fn_env[pname] = arg_vals[idx_p]

            disp_name = fn_info.get("qualified_name") or target_name
            call_expr = f"{disp_name}({', '.join(_format_display_value(v) for v in arg_vals)})"
            call_stack.append(call_expr)
            active_fn_names.append(target_name)
            cst_frames.append(
                {
                    "name": disp_name,
                    "param_names": list(fn_info["params"]),
                    "call_expr": call_expr,
                    "label": call_expr,
                    "state": "active",
                }
            )
            add_step(
                fn_info["start_line"],
                "FUNCTION_CALL",
                f"Entered `{call_expr}` from line {call_line}.",
                snapshot_vars(fn_env, fn_uninit, fn_await),
                call_stack,
                [],
                flow_phase="RECURSIVE_CALL" if is_recursive else "FUNCTION_CALL",
                flow_badge="RECUR" if is_recursive else "CALL",
                timeline_tag="Call",
                timeline_detail=f"{disp_name}()",
                jump_summary=f"Line {call_line} -> Entering `{call_expr}`",
                whats_happening=f"Calling `{call_expr}`",
                beginner_note=f"Entered `{call_expr}` with its own local parameter frame.",
                whats_not_happening="Previous stack frames stay paused until this call returns.",
                changed_variables=list(fn_info["params"]),
                call_frames=snapshot_frames(),
            )
            ret_val: Any = None
            try:
                _, ret_val = exec_range(
                    fn_info["start_line"] + 1,
                    fn_info["end_line"],
                    fn_env,
                    fn_uninit,
                    fn_await,
                    target_name,
                    fn_info["params"],
                )
            finally:
                cst_frames.pop()
                active_fn_names.pop()
                call_stack.pop()
            return ret_val

        oop_new_re = re.compile(
            r"^\s*(?:(?:public|private|protected|final|static|let|var|const|auto)\s+)?(?:([A-Za-z_]\w*)(?:\s*\*)*\s+)?([A-Za-z_]\w*)\s*=\s*new\s+([A-Za-z_]\w*)\s*\((.*)\)\s*;?\s*$"
        )
        method_call_re = re.compile(r"^\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\((.*)\)\s*;?\s*$")
        bare_call_re = re.compile(r"^\s*([A-Za-z_]\w*)\s*\((.*)\)\s*;?\s*$")

        def collect_statement(start_ln_1: int, max_ln: int) -> tuple[str, int, int]:
            """Collect a complete single- or multi-line statement cleanly."""
            raw0 = lines[start_ln_1 - 1]
            s0 = raw0.strip()
            if not s0 or s0 in {"{", "}", "};"} or s0.startswith(("//", "@")) or header_re.match(raw0):
                return "", start_ln_1, start_ln_1
            if s0.startswith("/*"):
                for k in range(start_ln_1, max_ln + 1):
                    if "*/" in lines[k - 1]:
                        return "", start_ln_1, k
                return "", start_ln_1, max_ln
            if s0.startswith("*"):
                return "", start_ln_1, start_ln_1

            is_ctrl_header = bool(re.match(r"^\s*(?:if|else\s+if|for|while|switch)\b", s0))
            chunks: list[str] = []
            paren = 0
            bracket = 0
            brace = 0
            quote: str | None = None
            escaped = False
            in_block_comment = False
            k = start_ln_1

            while k <= max_ln:
                raw_k = lines[k - 1]
                out_chars: list[str] = []
                i = 0
                n = len(raw_k)
                while i < n:
                    ch = raw_k[i]
                    if in_block_comment:
                        if ch == "*" and i + 1 < n and raw_k[i + 1] == "/":
                            in_block_comment = False
                            i += 2
                            continue
                        i += 1
                        continue
                    if escaped:
                        out_chars.append(ch)
                        escaped = False
                        i += 1
                        continue
                    if ch == "\\" and quote is not None:
                        out_chars.append(ch)
                        escaped = True
                        i += 1
                        continue
                    if quote is None:
                        if ch == "/" and i + 1 < n and raw_k[i + 1] == "/":
                            break
                        if ch == "/" and i + 1 < n and raw_k[i + 1] == "*":
                            in_block_comment = True
                            i += 2
                            continue
                    if ch in ('"', "'", "`"):
                        if quote is None:
                            quote = ch
                        elif quote == ch:
                            quote = None
                        out_chars.append(ch)
                        i += 1
                        continue
                    if quote is None:
                        if ch == "(":
                            paren += 1
                        elif ch == ")":
                            paren = max(0, paren - 1)
                        elif ch == "[":
                            bracket += 1
                        elif ch == "]":
                            bracket = max(0, bracket - 1)
                        elif ch == "{":
                            brace += 1
                        elif ch == "}":
                            brace = max(0, brace - 1)
                    out_chars.append(ch)
                    i += 1

                chunk = "".join(out_chars).strip()
                if chunk:
                    chunks.append(chunk)

                if quote is not None or in_block_comment or paren > 0 or bracket > 0:
                    k += 1
                    continue

                if is_ctrl_header:
                    break

                joined_so_far = " ".join(chunks)
                if brace > 0:
                    # Only collect multi-line brace blocks for array/initializer literals (`= { ... }`),
                    # never swallow function/method/class/else block bodies (`void foo() {`).
                    if "=" in joined_so_far.split("{", 1)[0]:
                        k += 1
                        continue
                    return "", start_ln_1, k

                joined = joined_so_far
                if language in {"c", "cpp", "java", "rust"}:
                    if joined.endswith(";"):
                        break
                    if k >= max_ln or lines[k].strip() in {"}", "};"}:
                        break
                    if re.match(r"^\s*(?:if|else|for|while|return|switch|case|default)\b", lines[k].strip()):
                        break
                    k += 1
                    continue

                if re.search(r"(?:\+\+|--)$", joined):
                    break
                if re.search(r"(?:<<|>>|&&|\|\||:=|\*\*|\?\?|[+\-*/%=,.?:&|^])$", joined):
                    k += 1
                    continue
                if k < max_ln:
                    nxt_strip = lines[k].strip()
                    if re.match(r"^(?:\.|<<|\+|&&|\|\||\)|\]|\})", nxt_strip) and not nxt_strip.startswith("}"):
                        k += 1
                        continue
                break

            end_stmt = min(k, max_ln)
            return " ".join(chunks), start_ln_1, end_stmt

        def find_top_level_assign_eq(stmt: str) -> tuple[int, str] | None:
            """Locate a top-level `=` or `:=` outside quotes, delimiters, and relational/arrow ops."""
            p_dep = 0
            b_dep = 0
            c_dep = 0
            q_ch: str | None = None
            esc = False
            i = 0
            n = len(stmt)
            while i < n:
                ch = stmt[i]
                if esc:
                    esc = False
                    i += 1
                    continue
                if ch == "\\" and q_ch is not None:
                    esc = True
                    i += 1
                    continue
                if ch in ('"', "'", "`"):
                    if q_ch is None:
                        q_ch = ch
                    elif q_ch == ch:
                        q_ch = None
                    i += 1
                    continue
                if q_ch is not None:
                    i += 1
                    continue
                if ch == "(":
                    p_dep += 1
                elif ch == ")":
                    p_dep = max(0, p_dep - 1)
                elif ch == "[":
                    b_dep += 1
                elif ch == "]":
                    b_dep = max(0, b_dep - 1)
                elif ch == "{":
                    c_dep += 1
                elif ch == "}":
                    c_dep = max(0, c_dep - 1)
                elif p_dep == 0 and b_dep == 0 and c_dep == 0:
                    if stmt[i : i + 2] == ":=":
                        return i, ":="
                    if ch == "=":
                        prev_c = stmt[i - 1] if i > 0 else ""
                        next_c = stmt[i + 1] if i + 1 < n else ""
                        if prev_c not in {"=", "!", "<", ">", "+", "-", "*", "/", "%", ":"} and next_c not in {"=", ">"}:
                            return i, "="
                i += 1
            return None

        def parse_parallel_assignment(stmt: str) -> tuple[list[str], list[str], str] | None:
            """Parse JS/TS `[a, b] = [b, a]` or Go `a, b = b, a` / `a, b := 1, 2`."""
            body = stmt.strip().rstrip(";").strip()
            for kw in ("const ", "let ", "var "):
                if body.startswith(kw):
                    body = body[len(kw) :].strip()
                    break
            eq_info = find_top_level_assign_eq(body)
            if eq_info is None:
                return None
            eq_idx, op_str = eq_info
            lhs_raw = body[:eq_idx].strip()
            rhs_raw = body[eq_idx + len(op_str) :].strip()
            if not lhs_raw or not rhs_raw:
                return None

            if lhs_raw.startswith("[") and lhs_raw.endswith("]") and rhs_raw.startswith("[") and rhs_raw.endswith("]"):
                lhs_parts = _split_top_level_args(lhs_raw[1:-1])
                rhs_parts = _split_top_level_args(rhs_raw[1:-1])
                if lhs_parts and len(lhs_parts) == len(rhs_parts):
                    return lhs_parts, rhs_parts, op_str
                return None

            lhs_parts = _split_top_level_args(lhs_raw)
            rhs_parts = _split_top_level_args(rhs_raw)
            if len(lhs_parts) >= 2 and len(lhs_parts) == len(rhs_parts):
                return lhs_parts, rhs_parts, op_str
            return None

        def exec_range(
            start_ln: int,
            end_ln: int,
            cur_env: dict[str, Any],
            cur_uninit: set[str],
            cur_await: set[str],
            cur_fn_name: str,
            cur_params: list[str],
            last_cond_eval: str | None = None,
            owner_obj: _CstObjectRef | None = None,
            owner_cls: str | None = None,
        ) -> tuple[bool, Any]:
            """Execute lines [start_ln..end_ln]. Return (returned, value)."""
            nonlocal stdin_cursor, needs_input, partial_trace, main_return_line, last_exec_line
            ln = start_ln
            while ln <= end_ln:
                bump_op()
                stripped, stmt_start, stmt_end = collect_statement(ln, end_ln)
                last_exec_line = max(last_exec_line, stmt_end)
                if not stripped:
                    ln = stmt_end + 1
                    continue
                raw_line = lines[stmt_end - 1]
                ln = stmt_start

                evaluator = _SafeExprEvaluator(cur_env, cur_uninit, cur_await, integer_div=integer_div)

                # Built-in library / container sort helpers (`Arrays.sort(arr)`, `std::sort(...)`, `arr.sort(...)`)
                java_sort_m = re.match(r"^\s*Arrays\.sort\s*\((.+)\)\s*;?\s*$", stripped)
                cpp_sort_m = re.match(r"^\s*(?:std::)?sort\s*\((.+)\)\s*;?\s*$", stripped)
                js_sort_m = re.match(r"^\s*([A-Za-z_]\w*)\.sort\s*\((.*)\)\s*;?\s*$", stripped)
                if java_sort_m or cpp_sort_m or js_sort_m:
                    sorted_name: str | None = None
                    try:
                        if java_sort_m:
                            sargs = _split_top_level_args(java_sort_m.group(1))
                            cand = sargs[0].strip() if sargs else ""
                            if cand in cur_env and isinstance(cur_env[cand], list):
                                target_lst = cur_env[cand]
                                if len(sargs) >= 3:
                                    lo_i = int(eval_with_user_calls(sargs[1], ln, cur_env, cur_uninit, cur_await)[0])
                                    hi_i = int(eval_with_user_calls(sargs[2], ln, cur_env, cur_uninit, cur_await)[0])
                                    target_lst[lo_i:hi_i] = sorted(target_lst[lo_i:hi_i])
                                else:
                                    target_lst.sort()
                                sorted_name = cand
                        elif cpp_sort_m:
                            sargs = _split_top_level_args(cpp_sort_m.group(1))
                            if sargs:
                                a0 = sargs[0].strip()
                                vec_m2 = re.match(r"^([A-Za-z_]\w*)\.begin\s*\(\s*\)$", a0)
                                if vec_m2 and vec_m2.group(1) in cur_env and isinstance(cur_env[vec_m2.group(1)], list):
                                    cur_env[vec_m2.group(1)].sort()
                                    sorted_name = vec_m2.group(1)
                                elif a0 in cur_env and isinstance(cur_env[a0], list):
                                    if len(sargs) >= 2 and re.match(rf"^{re.escape(a0)}\s*\+\s*(.+)$", sargs[1].strip()):
                                        cnt_expr2 = re.match(rf"^{re.escape(a0)}\s*\+\s*(.+)$", sargs[1].strip()).group(1)
                                        hi_i = int(eval_with_user_calls(cnt_expr2, ln, cur_env, cur_uninit, cur_await)[0])
                                        cur_env[a0][:hi_i] = sorted(cur_env[a0][:hi_i])
                                    else:
                                        cur_env[a0].sort()
                                    sorted_name = a0
                        elif js_sort_m and js_sort_m.group(1) in cur_env and isinstance(cur_env[js_sort_m.group(1)], list):
                            cand = js_sort_m.group(1)
                            cur_env[cand].sort()
                            sorted_name = cand
                    except Exception:
                        sorted_name = None

                    if sorted_name is not None:
                        arr_disp = _format_display_value(cur_env[sorted_name], for_var=True)
                        call_lbl = stripped.rstrip(";").strip()
                        add_step(
                            ln,
                            "DS_UPDATE",
                            f"Sorted `{sorted_name}` in place via `{call_lbl}`.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            end_line=stmt_end,
                            flow_phase="BODY_EXECUTE",
                            flow_badge="SORT",
                            timeline_tag="DS Update",
                            timeline_detail=f"sort({sorted_name})",
                            jump_summary=f"Sorted `{sorted_name}` at Line {ln}",
                            whats_happening=f"Sorting `{sorted_name}`",
                            beginner_note=f"Sorted `{sorted_name}` in ascending order -> `{sorted_name}` is now `{arr_disp}`.",
                            whats_not_happening="No console output is printed by sorting in place.",
                            changed_variables=[sorted_name],
                            call_frames=snapshot_frames(),
                        )
                        ln = stmt_end + 1
                        continue

                # 0. OOP Instantiation (`Employee emp = new PermanentEmployee();` or `let emp = new Sub();`)
                oop_m = oop_new_re.match(stripped)
                if oop_m:
                    decl_type = (oop_m.group(1) or "").strip()
                    var_name = oop_m.group(2).strip()
                    runtime_cls = oop_m.group(3).strip()
                    if decl_type in {"let", "var", "const", "auto"}:
                        decl_type = ""
                    cls_fields = resolve_class_fields(runtime_cls)
                    obj_ref = _CstObjectRef(
                        declared_class=decl_type or runtime_cls,
                        runtime_class=runtime_cls,
                        fields=cls_fields,
                    )
                    cur_env[var_name] = obj_ref
                    cur_uninit.discard(var_name)
                    cur_await.discard(var_name)
                    upcast_clause = (
                        f" (declared type `{decl_type}`)"
                        if decl_type and decl_type != runtime_cls
                        else ""
                    )
                    add_step(
                        ln,
                        "VARIABLE_ASSIGN",
                        f"Constructed `{runtime_cls}` instance stored in `{var_name}`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="INITIALIZE",
                        flow_badge="NEW OBJ",
                        timeline_tag="New Obj",
                        timeline_detail=f"{var_name} = new {runtime_cls}()",
                        jump_summary=f"Created `{runtime_cls}` object `{var_name}` at Line {ln}",
                        whats_happening=f"Instantiating `{runtime_cls}` into `{var_name}`",
                        beginner_note=f"Creates a `{runtime_cls}` object and stores its reference in `{var_name}`{upcast_clause}.",
                        whats_not_happening=f"Instance methods on `{var_name}` do not execute until explicitly called.",
                        changed_variables=[var_name],
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                # 0b. OOP Method Call (`emp.calculateSalary();` or `super.calculateSalary();`)
                mc_m = method_call_re.match(stripped)
                if mc_m and not stripped.startswith(("System.", "console.", "fmt.")):
                    recv_name, meth_name, raw_margs = mc_m.groups()
                    arg_vals = [
                        eval_with_user_calls(a, ln, cur_env, cur_uninit, cur_await)[0]
                        for a in _split_top_level_args(raw_margs)
                    ]
                    if recv_name == "super" and owner_obj is not None and owner_cls in class_registry:
                        parent_cls = class_registry[owner_cls].get("parent")
                        resolved_cls, fn_meta = resolve_class_method(parent_cls, meth_name)
                        if resolved_cls and fn_meta is not None:
                            exec_oop_method(owner_obj, resolved_cls, fn_meta, arg_vals, call_line=ln, is_override=False)
                            ln = stmt_end + 1
                            continue
                    recv_obj = owner_obj if recv_name in {"this", "self"} else cur_env.get(recv_name)
                    if isinstance(recv_obj, _CstObjectRef):
                        resolved_cls, fn_meta = resolve_class_method(recv_obj.runtime_class, meth_name)
                        if resolved_cls and fn_meta is not None:
                            is_poly = bool(
                                fn_meta.get("is_override")
                                or (recv_obj.declared_class and recv_obj.declared_class != resolved_cls)
                            )
                            exec_oop_method(recv_obj, resolved_cls, fn_meta, arg_vals, call_line=ln, is_override=is_poly)
                            ln = stmt_end + 1
                            continue

                # 0c. Standalone user function / sibling method call (`calculateSalary();` or `helper(x);`)
                bc_m = bare_call_re.match(stripped)
                if bc_m and bc_m.group(1) not in {"if", "while", "for", "switch", "return", "printf", "scanf", "puts", "sizeof"}:
                    bf_name, raw_bargs = bc_m.groups()
                    arg_vals = [
                        eval_with_user_calls(a, ln, cur_env, cur_uninit, cur_await)[0]
                        for a in _split_top_level_args(raw_bargs)
                    ]
                    if owner_obj is not None and owner_cls is not None:
                        resolved_cls, fn_meta = resolve_class_method(owner_cls, bf_name)
                        if resolved_cls and fn_meta is not None:
                            exec_oop_method(owner_obj, resolved_cls, fn_meta, arg_vals, call_line=ln, is_override=False)
                            ln = stmt_end + 1
                            continue
                    if bf_name in user_funcs:
                        exec_user_function(bf_name, arg_vals, call_line=ln)
                        ln = stmt_end + 1
                        continue

                # A. Input statements: C scanf / C++ cin / Go fmt.Scan
                scanf_m = re.search(r"\bscanf\s*\((.*)\)\s*;?\s*$", stripped)
                if scanf_m:
                    sargs = _split_top_level_args(scanf_m.group(1))
                    fmt_text = str(evaluator.eval(sargs[0])) if sargs else ""
                    specs = re.findall(r"%[-+0-9.*]*[hlL]*[diufsc]", fmt_text)
                    target_args = sargs[1:]
                    missing_amp_vars: list[str] = []
                    bound_desc: list[str] = []
                    changed: list[str] = []
                    step_err_dict: dict[str, Any] | None = None

                    for idx_arg, raw_arg in enumerate(target_args):
                        spec = specs[idx_arg] if idx_arg < len(specs) else "%d"
                        expected_type = _specifier_to_type(spec)
                        cleaned_arg = raw_arg.strip()
                        has_amp = cleaned_arg.startswith("&")
                        var_name = cleaned_arg.lstrip("&").strip()
                        changed.append(var_name)

                        if not has_amp and expected_type != "str":
                            missing_amp_vars.append(var_name)

                        if stdin_cursor < len(stdin_tokens):
                            tok = stdin_tokens[stdin_cursor]
                            stdin_cursor += 1
                            parsed, parse_err = _parse_typed_stdin_token(tok, expected_type, var_name)
                            if parse_err is not None and step_err_dict is None:
                                step_err_dict = parse_err.to_dict()
                            cur_env[var_name] = parsed
                            cur_uninit.discard(var_name)
                            cur_await.discard(var_name)
                            bound_desc.append(f"`{var_name}` = `{parsed}`")
                        else:
                            needs_input = True
                            cur_uninit.discard(var_name)
                            cur_await.add(var_name)
                            cur_env.pop(var_name, None)
                            prompt_label = f"{var_name} ({expected_type})"
                            if prompt_label not in input_prompts:
                                input_prompts.append(prompt_label)

                    if missing_amp_vars and step_err_dict is None:
                        v0 = missing_amp_vars[0]
                        step_err_dict = _SimStaticError(
                            "Missing Address-of Operator (&) in scanf",
                            f"`scanf` expects the memory address `&{v0}`, not the value `{v0}`.",
                            f"Change `{v0}` to `&{v0}` inside `scanf(...)`.",
                            line=ln,
                        ).to_dict()

                    if bound_desc:
                        add_step(
                            ln,
                            "INPUT_READ",
                            f"Read stdin values into {', '.join(changed)}.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="BODY_EXECUTE",
                            flow_badge="INPUT",
                            jump_summary=f"Read {', '.join(changed)} at Line {ln}",
                            whats_happening=f"Reading Input Into `{'`, `'.join(changed)}`",
                            beginner_note=f"`scanf()` read stdin and stored {', '.join(bound_desc)}.",
                            whats_not_happening="Does not print anything to the output screen.",
                            changed_variables=changed,
                            step_error=step_err_dict,
                            call_frames=snapshot_frames(),
                        )
                    else:
                        add_step(
                            ln,
                            "INPUT_READ",
                            f"Waiting for stdin values for {', '.join(changed)}.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            end_line=stmt_end,
                            flow_phase="BODY_EXECUTE",
                            flow_badge="INPUT",
                            jump_summary=f"Waiting for stdin ({', '.join(changed)}) at Line {ln}",
                            whats_happening=f"Waiting for Input (`{'`, `'.join(changed)}`)",
                            beginner_note=f"`scanf()` pauses here for `{'`, `'.join(changed)}`. Enter values in Program Input (stdin) to compute the exact result.",
                            whats_not_happening="Variables stay awaiting input — they are NOT concatenated or filled with garbage.",
                            changed_variables=changed,
                            step_error=step_err_dict,
                            call_frames=snapshot_frames(waiting_label=f"waiting for scanf ({', '.join(changed)})"),
                        )
                    ln = stmt_end + 1
                    continue

                if re.search(r"\b(?:std::)?cin\s*>>|\bfmt\.Scan(?:ln|f)?\s*\(", stripped):
                    if "cin" in stripped:
                        var_tokens = [v.strip() for v in re.split(r">>", re.split(r"\bcin\s*>>", stripped, maxsplit=1)[1].rstrip(";")) if v.strip()]
                    else:
                        gm = re.search(r"\bfmt\.Scan(?:ln|f)?\s*\((.*)\)", stripped)
                        var_tokens = [a.lstrip("&").strip() for a in _split_top_level_args(gm.group(1))] if gm else []
                    bound_desc = []
                    for var_name in var_tokens:
                        if stdin_cursor < len(stdin_tokens):
                            tok = stdin_tokens[stdin_cursor]
                            stdin_cursor += 1
                            parsed = int(tok) if re.fullmatch(r"-?\d+", tok) else (float(tok) if re.fullmatch(r"-?\d+\.\d+", tok) else tok)
                            cur_env[var_name] = parsed
                            cur_uninit.discard(var_name)
                            cur_await.discard(var_name)
                            bound_desc.append(f"`{var_name}` = `{parsed}`")
                        else:
                            needs_input = True
                            cur_uninit.discard(var_name)
                            cur_await.add(var_name)
                            if var_name not in input_prompts:
                                input_prompts.append(var_name)
                    add_step(
                        ln,
                        "INPUT_READ",
                        f"Read stdin into {', '.join(var_tokens)}." if bound_desc else f"Waiting for input for {', '.join(var_tokens)}.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        flow_phase="BODY_EXECUTE",
                        flow_badge="INPUT",
                        jump_summary=f"Input read at Line {ln}",
                        whats_happening=f"Reading Input Into {', '.join(var_tokens)}",
                        beginner_note=f"Bound {', '.join(bound_desc)} from stdin." if bound_desc else "Program waits for values in Program Input (stdin).",
                        whats_not_happening="Does not output anything yet." if bound_desc else "Dependent expressions wait for valid input.",
                        changed_variables=var_tokens,
                        call_frames=snapshot_frames(waiting_label=None if bound_desc else f"waiting for input ({', '.join(var_tokens)})"),
                    )
                    ln = stmt_end + 1
                    continue

                # B. Print / Output statements
                try:
                    printed, missing_in_print = _extract_multilang_print(stripped, evaluator)
                except _SimStaticError as err:
                    partial_trace = True
                    add_step(
                        ln,
                        "STEP_ERROR",
                        err.message,
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ERR",
                        jump_summary=f"Error at Line {ln}: {err.title}",
                        whats_happening=err.title,
                        beginner_note=err.message,
                        whats_not_happening="Output could not be formatted cleanly.",
                        step_error=err.to_dict(),
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue
                except Exception as exc:
                    partial_trace = True
                    err_obj = _SimStaticError(
                        "Unsupported output expression",
                        f"Could not evaluate output expression on line {ln}: {exc}",
                        "Simplify the expression or pass standard variables, indexed elements, or formatted strings.",
                        line=ln,
                    )
                    add_step(
                        ln,
                        "STEP_ERROR",
                        err_obj.message,
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ERR",
                        jump_summary=f"Error at Line {ln}: {err_obj.title}",
                        whats_happening=err_obj.title,
                        beginner_note=err_obj.message,
                        whats_not_happening="Output expression could not be evaluated statically.",
                        step_error=err_obj.to_dict(),
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                if printed is None and _OUTPUT_STMT_HINT_RE.search(stripped):
                    partial_trace = True
                    err_obj = _SimStaticError(
                        "Unsupported output expression",
                        f"Could not statically parse output call on line {ln}: {stripped}",
                        "Keep the output statement using supported formatting helpers or basic expressions.",
                        line=ln,
                    )
                    add_step(
                        ln,
                        "STEP_ERROR",
                        err_obj.message,
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ERR",
                        jump_summary=f"Error at Line {ln}: {err_obj.title}",
                        whats_happening=err_obj.title,
                        beginner_note=err_obj.message,
                        whats_not_happening="Console output was skipped because the call syntax was unsupported.",
                        step_error=err_obj.to_dict(),
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                if printed is not None:
                    stdout_chunks.append(printed)
                    preview = printed.replace("\n", "\\n")
                    if missing_in_print:
                        needed = ", ".join(missing_in_print[0].vars_needed)
                        note = f"Printed `{preview}`, substituting a placeholder because `{needed}` still needs input."
                        not_happ = f"Exact computed result is withheld until `{needed}` is provided in stdin."
                    else:
                        printf_m = re.search(r"\bprintf\s*\((.*)\)\s*;?\s*$", stripped)
                        pargs = _split_top_level_args(printf_m.group(1)) if printf_m else []
                        if len(pargs) == 2 and re.fullmatch(r"[A-Za-z_]\w*", pargs[1].strip()):
                            vname = pargs[1].strip()
                            vval = cur_env.get(vname, preview)
                            note = f"`{vname}` is `{vval}`, and `printf()` prints it."
                        else:
                            note = f"Evaluated arguments and wrote `{preview}` to stdout."
                        not_happ = "Does not modify variables in memory."
                    add_step(
                        ln,
                        "CONSOLE_OUTPUT",
                        f"Printed `{preview}` to stdout.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="PRINT",
                        jump_summary=f"Output `{preview}` at Line {ln}",
                        whats_happening="Printing to Console (stdout)",
                        beginner_note=note,
                        whats_not_happening=not_happ,
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                # C. Return statement (supports recursive expansion + unwinding + halting condition)
                ret_match = ret_re.match(stripped)
                if ret_match:
                    if cur_fn_name == "main" or cur_fn_name == func_name:
                        main_return_line = ln
                    ret_expr = (ret_match.group(1) or "").strip()
                    if ret_expr:
                        ret_val, already_emitted = eval_with_user_calls(
                            ret_expr,
                            ln,
                            cur_env,
                            cur_uninit,
                            cur_await,
                            last_cond_eval=last_cond_eval,
                            is_return_stmt=True,
                        )
                        if already_emitted:
                            return True, ret_val
                    else:
                        ret_val = None

                    ret_str = "void" if ret_val is None else _format_display_value(ret_val)
                    is_recursive_base = (
                        cst_frames
                        and active_fn_names.count(cur_fn_name) >= 2
                        and bool(cur_params)
                    )
                    if cst_frames:
                        cst_frames[-1]["label"] = f"{cst_frames[-1]['call_expr']} = {ret_str}"
                        cst_frames[-1]["state"] = "base_case" if is_recursive_base else "returning"
                    if is_recursive_base:
                        p0 = cur_params[0]
                        p0_val = cur_env.get(p0)
                        b_note = (
                            f"Now `{p0}` is `{p0_val}`, so the function does not call itself again. "
                            f"It just returns `{ret_str}`. This is the halting condition."
                        )
                    else:
                        b_note = f"`return {ret_str}` ends `{cur_fn_name}()` with value `{ret_str}`."
                    add_step(
                        ln,
                        "RETURN",
                        f"Returned `{ret_str}` from `{cur_fn_name}()`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        flow_phase="RETURN",
                        flow_badge="RET",
                        jump_summary=f"Returning `{ret_str}` at Line {ln}",
                        whats_happening="Base Case Reached" if is_recursive_base else f"Returning `{ret_str}`",
                        beginner_note=b_note,
                        whats_not_happening="Nothing else inside this function runs after `return`.",
                        call_frames=snapshot_frames(),
                    )
                    return True, ret_val

                # D. Bounded `for (init; cond; update)` / Go `for init; cond; update {` loops
                for_m = for_c_re.match(stripped)
                if for_m:
                    has_brace = "{" in raw_line or (stmt_end < end_ln and lines[stmt_end].strip().startswith("{"))
                    block_end = find_matching_brace(stmt_end, end_ln) if has_brace else min(stmt_end + 1, end_ln)
                    last_exec_line = max(last_exec_line, block_end)
                    g_init = for_m.group(1) if for_m.group(1) is not None else for_m.group(4)
                    g_cond = for_m.group(2) if for_m.group(2) is not None else for_m.group(5)
                    g_upd = for_m.group(3) if for_m.group(3) is not None else for_m.group(6)
                    init_part, cond_part, upd_part = (
                        (g_init or "").strip(),
                        (g_cond or "").strip(),
                        (g_upd or "").strip(),
                    )
                    if init_part:
                        decl_init = _DECL_STMT_RE.match(init_part + ";")
                        if decl_init:
                            for vname, vrhs in _parse_c_style_decl_items(decl_init.group(1)):
                                if vrhs is not None:
                                    cur_env[vname] = eval_decl_rhs(vrhs, ln, cur_env, cur_uninit, cur_await)
                                    cur_uninit.discard(vname)
                                    cur_await.discard(vname)
                                else:
                                    cur_uninit.add(vname)
                        elif "=" in init_part:
                            vname, vrhs = init_part.split("=", 1)
                            vname = vname.strip().rstrip(":").strip()
                            cur_env[vname] = eval_decl_rhs(vrhs, ln, cur_env, cur_uninit, cur_await)
                            cur_uninit.discard(vname)
                            cur_await.discard(vname)

                    it_num = 0
                    while True:
                        bump_op()
                        ev_loop = _SafeExprEvaluator(cur_env, cur_uninit, cur_await, integer_div=integer_div)
                        try:
                            cond_res = bool(ev_loop.eval(cond_part)) if cond_part else True
                        except _SimStaticError as err:
                            add_step(
                                ln,
                                "STEP_ERROR",
                                err.message,
                                snapshot_vars(cur_env, cur_uninit, cur_await),
                                call_stack,
                                [],
                                flow_phase="TERMINATE",
                                flow_badge="ERR",
                                jump_summary=f"Stopped at Line {ln}: {err.title}",
                                whats_happening=err.title,
                                beginner_note=err.message,
                                whats_not_happening="Loop cannot continue after an error.",
                                step_error=err.to_dict(),
                                call_frames=snapshot_frames(),
                            )
                            return True, None
                        cond_eval = _eval_condition_display(cond_part or "true", cur_env)
                        if cond_res:
                            it_num += 1
                        l_state = {"iteration": it_num, "condition": cond_part or "true", "status": "entering_body" if cond_res else "exiting"}
                        add_step(
                            ln,
                            "CONDITION_TRUE" if cond_res else "CONDITION_FALSE",
                            f"Loop condition `{cond_part or 'true'}` evaluated to `{cond_res}`.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="CONDITION_EVAL",
                            flow_badge="LOOP" if cond_res else "COND",
                            condition_expression=cond_part or "true",
                            condition_result="TRUE" if cond_res else "FALSE",
                            jump_summary=f"Iteration {it_num}: `{cond_part}` is True -> Body" if cond_res else f"Loop condition `{cond_part}` False -> Exit",
                            whats_happening=f"Checking For-Loop Condition `{cond_part}`",
                            beginner_note=f"Iteration {it_num}: `{cond_eval}` is `true`, so the loop body runs." if cond_res else f"`{cond_eval}` is `false`, so the loop ends.",
                            whats_not_happening="Code after the loop waits until exit." if cond_res else "Loop body is skipped now.",
                            loop_state=l_state,
                            call_frames=snapshot_frames(loop_state=l_state),
                        )
                        if not cond_res:
                            break
                        if block_end > stmt_end:
                            returned, rval = exec_range(stmt_end + 1, block_end - 1, cur_env, cur_uninit, cur_await, cur_fn_name, cur_params, last_cond_eval=cond_eval)
                            if returned:
                                return True, rval
                        if upd_part:
                            inc_m = inc_dec_re.match(upd_part + ";")
                            if inc_m:
                                v = inc_m.group(1) or inc_m.group(4)
                                op = inc_m.group(2) or inc_m.group(3)
                                if v in cur_env and isinstance(cur_env[v], (int, float)):
                                    cur_env[v] = cur_env[v] + 1 if op == "++" else cur_env[v] - 1
                            elif "=" in upd_part:
                                aug_m = aug_re.match(upd_part + ";")
                                if aug_m:
                                    v, op, rhs = aug_m.groups()
                                    if v in cur_env and isinstance(cur_env[v], (int, float)):
                                        rval = ev_loop.eval(rhs)
                                        if isinstance(rval, (int, float)):
                                            cur_env[v] = cur_env[v] + rval if op == "+=" else cur_env[v] - rval
                                else:
                                    uv, urhs = upd_part.split("=", 1)
                                    uv = uv.strip()
                                    if re.fullmatch(r"[A-Za-z_]\w*", uv):
                                        cur_env[uv] = eval_decl_rhs(urhs, ln, cur_env, cur_uninit, cur_await)
                        back_state = {"iteration": it_num, "condition": cond_part or "true", "status": "looping_back"}
                        add_step(
                            block_end,
                            "LOOP_ITERATION",
                            f"Completed iteration {it_num}; updated `{upd_part}` and looping back to Line {ln}.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="LOOP_BACK",
                            flow_badge="BACK",
                            jump_summary=f"Updated `{upd_part}` -> Looping back to Line {ln}",
                            whats_happening=f"End of Iteration {it_num} — Looping Back",
                            beginner_note=f"Executed update `{upd_part}` and jumped back to check `{cond_part}`.",
                            whats_not_happening="Code after the loop has not started yet.",
                            loop_state=back_state,
                            call_frames=snapshot_frames(loop_state=back_state),
                        )
                    ln = block_end + 1
                    continue

                # E. Bounded `while (cond)` loops
                while_m = while_re.match(stripped)
                if while_m:
                    has_brace = "{" in raw_line or (stmt_end < end_ln and lines[stmt_end].strip().startswith("{"))
                    block_end = find_matching_brace(stmt_end, end_ln) if has_brace else min(stmt_end + 1, end_ln)
                    last_exec_line = max(last_exec_line, block_end)
                    cond_part = while_m.group(1).strip()
                    it_num = 0
                    while True:
                        bump_op()
                        ev_loop = _SafeExprEvaluator(cur_env, cur_uninit, cur_await, integer_div=integer_div)
                        try:
                            cond_res = bool(ev_loop.eval(cond_part))
                        except _SimStaticError as err:
                            add_step(
                                ln,
                                "STEP_ERROR",
                                err.message,
                                snapshot_vars(cur_env, cur_uninit, cur_await),
                                call_stack,
                                [],
                                flow_phase="TERMINATE",
                                flow_badge="ERR",
                                jump_summary=f"Stopped at Line {ln}: {err.title}",
                                whats_happening=err.title,
                                beginner_note=err.message,
                                whats_not_happening="Loop cannot continue after an error.",
                                step_error=err.to_dict(),
                                call_frames=snapshot_frames(),
                            )
                            return True, None
                        cond_eval = _eval_condition_display(cond_part, cur_env)
                        if cond_res:
                            it_num += 1
                        l_state = {"iteration": it_num, "condition": cond_part, "status": "entering_body" if cond_res else "exiting"}
                        add_step(
                            ln,
                            "CONDITION_TRUE" if cond_res else "CONDITION_FALSE",
                            f"While condition `{cond_part}` evaluated to `{cond_res}`.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="CONDITION_EVAL",
                            flow_badge="LOOP" if cond_res else "COND",
                            condition_expression=cond_part,
                            condition_result="TRUE" if cond_res else "FALSE",
                            jump_summary=f"While `{cond_part}` True -> Body" if cond_res else f"While `{cond_part}` False -> Exit",
                            whats_happening=f"Checking While Condition `{cond_part}`",
                            beginner_note=f"Iteration {it_num}: `{cond_eval}` is `true`." if cond_res else f"`{cond_eval}` is `false`; exiting loop.",
                            whats_not_happening="Statements after the loop wait until exit." if cond_res else "Loop body is skipped.",
                            loop_state=l_state,
                            call_frames=snapshot_frames(loop_state=l_state),
                        )
                        if not cond_res:
                            break
                        if block_end > stmt_end:
                            returned, rval = exec_range(stmt_end + 1, block_end - 1, cur_env, cur_uninit, cur_await, cur_fn_name, cur_params, last_cond_eval=cond_eval)
                            if returned:
                                return True, rval
                        back_state = {"iteration": it_num, "condition": cond_part, "status": "looping_back"}
                        add_step(
                            block_end,
                            "LOOP_ITERATION",
                            f"End of while body; looping back to Line {ln}.",
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="LOOP_BACK",
                            flow_badge="BACK",
                            jump_summary=f"Looping back to Line {ln}",
                            whats_happening=f"End of Iteration {it_num} — Looping Back",
                            loop_state=back_state,
                            call_frames=snapshot_frames(loop_state=back_state),
                        )
                    ln = block_end + 1
                    continue

                # F. `if (...) { ... } else { ... }` conditionals
                if_m = if_re.match(stripped)
                if if_m:
                    cond_expr = (if_m.group(1) or if_m.group(2) or "").strip()
                    try:
                        cond_val = evaluator.eval(cond_expr)
                    except _SimStaticError as err:
                        add_step(
                            ln,
                            "STEP_ERROR",
                            err.message,
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="TERMINATE",
                            flow_badge="ERR",
                            jump_summary=f"Stopped at Line {ln}: {err.title}",
                            whats_happening=err.title,
                            beginner_note=err.message,
                            whats_not_happening="Subsequent statements do not run after an error.",
                            step_error=err.to_dict(),
                            call_frames=snapshot_frames(),
                        )
                        return True, None
                    cond_eval = _eval_condition_display(cond_expr, cur_env)
                    taken = True if isinstance(cond_val, _MissingValue) else bool(cond_val)
                    has_if_brace = "{" in raw_line or (stmt_end < end_ln and lines[stmt_end].strip().startswith("{"))
                    if_end = find_matching_brace(stmt_end, end_ln) if has_if_brace else min(stmt_end + 1, end_ln)
                    last_exec_line = max(last_exec_line, if_end)
                    else_start = None
                    else_end = if_end
                    if if_end < end_ln and lines[if_end].strip().startswith("else"):
                        else_start = if_end + 1
                        else_end = find_matching_brace(else_start, end_ln) if "{" in lines[else_start - 1] else min(else_start + 1, end_ln)
                    elif lines[if_end - 1].strip().startswith("} else"):
                        else_start = if_end
                        else_end = find_matching_brace(else_start, end_ln)

                    if taken:
                        not_happ = (
                            f"The `else` branch (L{else_start}–L{else_end}) is skipped because `{cond_eval}` is `true`."
                            if else_start
                            else "Execution enters the `if` body."
                        )
                    else:
                        not_happ = f"The `if` body (L{stmt_end + 1}–L{if_end}) is skipped because `{cond_eval}` is `false`."

                    add_step(
                        ln,
                        "CONDITION_TRUE" if taken else "CONDITION_FALSE",
                        f"Condition `{cond_expr}` evaluated to `{taken}`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="CONDITION_EVAL",
                        flow_badge="COND",
                        condition_expression=cond_expr,
                        condition_result="TRUE" if taken else "FALSE",
                        jump_summary=f"Condition `{cond_expr}` is {'True' if taken else 'False'}",
                        whats_happening=f"Checking Condition `{cond_expr}`",
                        beginner_note=f"`{cond_eval}` is `{'true' if taken else 'false'}`, so execution enters the `{'if' if taken else 'else'}` branch.",
                        whats_not_happening=not_happ,
                        call_frames=snapshot_frames(),
                    )
                    if taken and if_end > stmt_end:
                        returned, rval = exec_range(stmt_end + 1, if_end - 1, cur_env, cur_uninit, cur_await, cur_fn_name, cur_params, last_cond_eval=cond_eval)
                        if returned:
                            return True, rval
                    elif not taken and else_start and else_end > else_start:
                        returned, rval = exec_range(else_start + 1, else_end - 1, cur_env, cur_uninit, cur_await, cur_fn_name, cur_params, last_cond_eval=cond_eval)
                        if returned:
                            return True, rval
                    ln = (else_end if else_start else if_end) + 1
                    continue

                # G. Declarations (`int a, b;`, `int arr[] = {5, 3};`, or `int result = sum(3);`)
                decl_m = _DECL_STMT_RE.match(stripped)
                if decl_m and "(" not in stripped.split("=", 1)[0]:
                    decl_items = _parse_c_style_decl_items(decl_m.group(1))
                    decl_dims = _parse_array_decl_dims(decl_m.group(1))
                    if decl_items:
                        changed_vars: list[str] = []
                        uninit_names: list[str] = []
                        init_descs: list[str] = []
                        for vname, vrhs in decl_items:
                            changed_vars.append(vname)
                            if vrhs is None and vname in decl_dims:
                                dim_vals = [
                                    max(0, min(200, int(evaluator.eval(d))))
                                    for d in decl_dims[vname]
                                    if isinstance(evaluator.eval(d), int)
                                ]
                                if len(dim_vals) == 1:
                                    cur_env[vname] = [
                                        _MissingValue((f"{vname}[{k}]",), reason="uninitialized")
                                        for k in range(dim_vals[0])
                                    ]
                                elif len(dim_vals) >= 2:
                                    cur_env[vname] = [
                                        [
                                            _MissingValue((f"{vname}[{r}][{c}]",), reason="uninitialized")
                                            for c in range(dim_vals[1])
                                        ]
                                        for r in range(dim_vals[0])
                                    ]
                                else:
                                    cur_env[vname] = []
                                cur_uninit.discard(vname)
                                cur_await.discard(vname)
                                init_descs.append(f"`{vname}` = `{_format_display_value(cur_env[vname], for_var=True)}`")
                            elif vrhs is None:
                                cur_uninit.add(vname)
                                cur_env.pop(vname, None)
                                uninit_names.append(vname)
                            else:
                                val = eval_decl_rhs(vrhs, ln, cur_env, cur_uninit, cur_await)
                                cur_env[vname] = val
                                cur_uninit.discard(vname)
                                cur_await.discard(vname)
                                if owner_obj is not None and vname in owner_obj.fields:
                                    owner_obj.fields[vname] = val
                                init_descs.append(f"`{vname}` = `{_format_display_value(val, for_var=True)}`")

                        if init_descs and not uninit_names:
                            add_step(
                                ln,
                                "VARIABLE_ASSIGN",
                                f"Declared and initialized {', '.join(init_descs)}.",
                                snapshot_vars(cur_env, cur_uninit, cur_await),
                                call_stack,
                                [],
                                end_line=stmt_end,
                                flow_phase="INITIALIZE",
                                flow_badge="INIT",
                                jump_summary=f"Initialized {', '.join(changed_vars)} at Line {ln}",
                                whats_happening=f"Initializing `{'`, `'.join(changed_vars)}`",
                                beginner_note=f"Stored {', '.join(init_descs)} in memory.",
                                whats_not_happening="Does not print anything to the console.",
                                changed_variables=changed_vars,
                                call_frames=snapshot_frames(),
                            )
                        else:
                            joined = " and ".join(changed_vars) if len(changed_vars) <= 2 else ", ".join(changed_vars)
                            add_step(
                                ln,
                                "DECLARE",
                                f"Declared variable(s) `{', '.join(changed_vars)}` without initial values.",
                                snapshot_vars(cur_env, cur_uninit, cur_await),
                                call_stack,
                                [],
                                end_line=stmt_end,
                                flow_phase="INITIALIZE",
                                flow_badge="DECL",
                                jump_summary=f"Declared {joined} (uninitialized) at Line {ln}",
                                whats_happening=f"Declaring Variables {joined}",
                                beginner_note=f"Reserves memory slots for `{joined}`. Currently their values are uninitialized.",
                                whats_not_happening="Does NOT assign starting values or print anything yet.",
                                changed_variables=changed_vars,
                                call_frames=snapshot_frames(),
                            )
                        ln = stmt_end + 1
                        continue

                # H0a. Destructuring / parallel swap (`[arr[j], arr[j + 1]] = [arr[j + 1], arr[j]];` or `a, b = b, a`)
                par_swap = (
                    parse_parallel_assignment(stripped)
                    if not stripped.startswith(("if", "else", "for", "while", "switch", "return"))
                    else None
                )
                if par_swap is not None:
                    lhs_parts, rhs_parts, _par_op = par_swap
                    try:
                        # 1. Evaluate all RHS expressions before mutating any LHS target.
                        rhs_vals = [eval_decl_rhs(r_expr, ln, cur_env, cur_uninit, cur_await) for r_expr in rhs_parts]

                        # 2. Resolve and bounds-check all LHS targets and capture old values first.
                        resolved_targets: list[dict[str, Any]] = []
                        for l_expr in lhs_parts:
                            l_clean = l_expr.strip()
                            sub_info = extract_subscript_lhs(l_clean)
                            if sub_info is not None:
                                arr_name, idx_exprs = sub_info
                                container: Any = cur_env.get(arr_name)
                                if not isinstance(container, list):
                                    raise _SimStaticError(
                                        "Invalid Array Assignment",
                                        f"{arr_name} is not an initialized array or list.",
                                        f"Declare {arr_name} as an array/list before assigning {l_clean}.",
                                        line=ln,
                                    )
                                eval_indices: list[int] = []
                                for idx_e in idx_exprs:
                                    idx_v, _ = eval_with_user_calls(idx_e, ln, cur_env, cur_uninit, cur_await)
                                    if not isinstance(idx_v, int):
                                        raise _SimStaticError(
                                            "Invalid Array Index",
                                            f"Index {idx_e} evaluated to {_format_display_value(idx_v)} instead of an integer.",
                                            "Use integer indices when writing to array elements.",
                                            line=ln,
                                        )
                                    eval_indices.append(idx_v)
                                target_list: Any = container
                                for step_idx in eval_indices[:-1]:
                                    if step_idx < 0 or step_idx >= len(target_list) or not isinstance(target_list[step_idx], list):
                                        raise _SimStaticError(
                                            "Index Out of Bounds",
                                            f"Index {step_idx} is out of bounds for {arr_name} (length {len(target_list)}).",
                                            f"Keep indices within 0 to {max(0, len(target_list) - 1)}.",
                                            line=ln,
                                        )
                                    target_list = target_list[step_idx]
                                last_idx = eval_indices[-1]
                                if last_idx < 0 or last_idx >= len(target_list):
                                    raise _SimStaticError(
                                        "Index Out of Bounds",
                                        f"Index {last_idx} is out of bounds for {arr_name} (length {len(target_list)}).",
                                        f"Keep index {last_idx} within 0 to {max(0, len(target_list) - 1)}.",
                                        line=ln,
                                    )
                                idx_br = "".join(f"[{iv}]" for iv in eval_indices)
                                resolved_targets.append(
                                    {
                                        "kind": "subscript",
                                        "root": arr_name,
                                        "display": f"{arr_name}{idx_br}",
                                        "container": container,
                                        "target_list": target_list,
                                        "index": last_idx,
                                        "old_val": target_list[last_idx],
                                    }
                                )
                            elif re.fullmatch(r"[A-Za-z_]\w*", l_clean):
                                resolved_targets.append(
                                    {
                                        "kind": "var",
                                        "root": l_clean,
                                        "display": l_clean,
                                        "old_val": cur_env.get(l_clean, _MissingValue((l_clean,), reason="uninitialized")),
                                    }
                                )
                            else:
                                raise _SimStaticError(
                                    "Unsupported assignment expression",
                                    f"Could not statically parse assignment target on line {ln}: {l_clean}",
                                    "Use plain variable names or indexed array targets inside destructuring assignments.",
                                    line=ln,
                                )

                        # 3. Apply all mutations atomically.
                        changed_vars_par: list[str] = []
                        has_sub_target = False
                        for tgt, new_v in zip(resolved_targets, rhs_vals):
                            if tgt["kind"] == "subscript":
                                has_sub_target = True
                                tgt["target_list"][tgt["index"]] = new_v
                            else:
                                cur_env[tgt["root"]] = new_v
                                cur_uninit.discard(tgt["root"])
                                cur_await.discard(tgt["root"])
                                if owner_obj is not None and tgt["root"] in owner_obj.fields:
                                    owner_obj.fields[tgt["root"]] = new_v
                            if tgt["root"] not in changed_vars_par:
                                changed_vars_par.append(tgt["root"])

                        if len(resolved_targets) == 2:
                            t0, t1 = resolved_targets[0], resolved_targets[1]
                            o0 = _format_display_value(t0["old_val"], for_var=True)
                            o1 = _format_display_value(t1["old_val"], for_var=True)
                            if t0["kind"] == "subscript" and t1["kind"] == "subscript" and t0["root"] == t1["root"]:
                                arr_r = t0["root"]
                                arr_now = _format_display_value(cur_env[arr_r], for_var=True)
                                b_note = f"Swapped `{t0['display']}` (`{o0}`) and `{t1['display']}` (`{o1}`) -> `{arr_r}` is now `{arr_now}`."
                                tl_det = f"swap {t0['display']} <-> {t1['display']}"
                                wh_h = f"Swapping `{t0['display']}` and `{t1['display']}`"
                            else:
                                n0 = _format_display_value(rhs_vals[0], for_var=True)
                                n1 = _format_display_value(rhs_vals[1], for_var=True)
                                b_note = f"Assigned `{t0['display']}` = `{n0}` and `{t1['display']}` = `{n1}` simultaneously."
                                tl_det = f"{t0['display']}, {t1['display']} = ..."
                                wh_h = f"Parallel Swap / Assign `{t0['display']}`, `{t1['display']}`"
                        else:
                            tgt_summary = ", ".join(f"`{t['display']}`" for t in resolved_targets)
                            b_note = f"Destructured {len(resolved_targets)} values into {tgt_summary} simultaneously."
                            tl_det = ", ".join(t["display"] for t in resolved_targets[:3])
                            wh_h = f"Destructuring Assignment ({len(resolved_targets)} targets)"

                        add_step(
                            ln,
                            "DS_UPDATE" if has_sub_target else "VARIABLE_ASSIGN",
                            b_note,
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            end_line=stmt_end,
                            flow_phase="BODY_EXECUTE",
                            flow_badge="SWAP" if len(resolved_targets) == 2 else "ASSIGN",
                            timeline_tag="DS Update" if has_sub_target else "Assign",
                            timeline_detail=tl_det,
                            jump_summary=f"{wh_h} at Line {ln}",
                            whats_happening=wh_h,
                            beginner_note=b_note,
                            whats_not_happening="RHS expressions were all read before updating LHS targets.",
                            changed_variables=changed_vars_par,
                            call_frames=snapshot_frames(),
                        )
                        ln = stmt_end + 1
                        continue
                    except _SimStaticError as err:
                        partial_trace = True
                        add_step(
                            ln,
                            "STEP_ERROR",
                            err.message,
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            end_line=stmt_end,
                            flow_phase="TERMINATE",
                            flow_badge="ERR",
                            jump_summary=f"Stopped at Line {ln}: {err.title}",
                            whats_happening=err.title,
                            beginner_note=err.message,
                            whats_not_happening="Subsequent statements do not run after an error.",
                            step_error=err.to_dict(),
                            call_frames=snapshot_frames(),
                        )
                        return True, None

                # H0. Subscript increments / compound writes / element mutations (`arr[j] = ...;`)
                sub_inc_m = re.match(
                    r"^\s*(?:([A-Za-z_]\w*(?:\s*\[[^\]]+\])+)\s*(\+\+|--)|(\+\+|--)\s*([A-Za-z_]\w*(?:\s*\[[^\]]+\])+))\s*;?\s*$",
                    stripped,
                )
                sub_aug_m = re.match(
                    r"^\s*([A-Za-z_]\w*(?:\s*\[[^\]]+\])+)\s*(\+=|-=|\*=|/=)\s*(.+?)\s*;?\s*$",
                    stripped,
                )
                sub_assign_m = re.match(
                    r"^\s*([A-Za-z_]\w*(?:\s*\[[^\]]+\])+)\s*=\s*(.+?)\s*;?\s*$",
                    stripped,
                )
                if (sub_inc_m or sub_aug_m or (sub_assign_m and not stripped.startswith(("if", "else", "for", "while", "switch", "return")))):
                    try:
                        if sub_inc_m:
                            lhs_txt = sub_inc_m.group(1) or sub_inc_m.group(4)
                            op_txt = sub_inc_m.group(2) or sub_inc_m.group(3)
                            rhs_txt = None
                        elif sub_aug_m:
                            lhs_txt, op_txt, rhs_txt = sub_aug_m.groups()
                        else:
                            assert sub_assign_m is not None
                            lhs_txt, rhs_txt = sub_assign_m.groups()
                            op_txt = "="

                        parsed_sub = extract_subscript_lhs(lhs_txt)
                        if parsed_sub is not None:
                            arr_name, idx_exprs = parsed_sub
                            container: Any = cur_env.get(arr_name)
                            if not isinstance(container, list):
                                raise _SimStaticError(
                                    "Invalid Array Assignment",
                                    f"`{arr_name}` is not an initialized array or list.",
                                    f"Declare `{arr_name}` as an array/list before assigning `{lhs_txt}`.",
                                    line=ln,
                                )
                            eval_indices: list[int] = []
                            for idx_e in idx_exprs:
                                idx_val, _ = eval_with_user_calls(idx_e, ln, cur_env, cur_uninit, cur_await)
                                if not isinstance(idx_val, int):
                                    raise _SimStaticError(
                                        "Invalid Array Index",
                                        f"Index `{idx_e}` evaluated to `{_format_display_value(idx_val)}` instead of an integer.",
                                        "Use integer indices when writing to array elements.",
                                        line=ln,
                                    )
                                eval_indices.append(idx_val)

                            target_list: Any = container
                            for step_idx in eval_indices[:-1]:
                                if step_idx < 0 or step_idx >= len(target_list) or not isinstance(target_list[step_idx], list):
                                    raise _SimStaticError(
                                        "Index Out of Bounds",
                                        f"Index `{step_idx}` is out of bounds for `{arr_name}` (length {len(target_list)}).",
                                        f"Keep indices within `0` to `{max(0, len(target_list) - 1)}`.",
                                        line=ln,
                                    )
                                target_list = target_list[step_idx]

                            last_idx = eval_indices[-1]
                            if last_idx < 0 or last_idx >= len(target_list):
                                raise _SimStaticError(
                                    "Index Out of Bounds",
                                    f"Index `{last_idx}` is out of bounds for `{arr_name}` (length {len(target_list)}).",
                                    f"Keep index `{last_idx}` within `0` to `{max(0, len(target_list) - 1)}`.",
                                    line=ln,
                                )

                            old_val = target_list[last_idx]
                            if sub_inc_m:
                                if not isinstance(old_val, (int, float)):
                                    raise _SimStaticError(
                                        "Invalid Increment Target",
                                        f"Cannot apply `{op_txt}` to `{arr_name}[{last_idx}]`.",
                                        "Ensure the array element holds a numeric value before incrementing.",
                                        line=ln,
                                    )
                                new_val = old_val + 1 if op_txt == "++" else old_val - 1
                            elif sub_aug_m and rhs_txt is not None:
                                rval, _ = eval_with_user_calls(rhs_txt, ln, cur_env, cur_uninit, cur_await)
                                if not isinstance(old_val, (int, float)) or not isinstance(rval, (int, float)):
                                    raise _SimStaticError(
                                        "Invalid Compound Assignment",
                                        f"Cannot apply `{op_txt}` to `{lhs_txt}`.",
                                        "Ensure both operands are numeric.",
                                        line=ln,
                                    )
                                if op_txt == "+=":
                                    new_val = old_val + rval
                                elif op_txt == "-=":
                                    new_val = old_val - rval
                                elif op_txt == "*=":
                                    new_val = old_val * rval
                                elif op_txt == "/=" and rval != 0:
                                    new_val = int(old_val / rval) if integer_div else old_val / rval
                                else:
                                    raise _SimStaticError("Division by Zero", "Division by 0 at runtime.", "Ensure divisor is non-zero.", line=ln)
                            else:
                                assert rhs_txt is not None
                                new_val = eval_decl_rhs(rhs_txt, ln, cur_env, cur_uninit, cur_await)

                            target_list[last_idx] = new_val
                            idx_bracket = "".join(f"[{iv}]" for iv in eval_indices)
                            old_disp = _format_display_value(old_val, for_var=True)
                            new_disp = _format_display_value(new_val, for_var=True)
                            arr_disp = _format_display_value(container, for_var=True)
                            is_dp_arr = arr_name.lower() in {"dp", "memo", "cache", "tab", "table"}
                            add_step(
                                ln,
                                "DP_TRANSITION" if is_dp_arr else "DS_UPDATE",
                                f"Updated `{arr_name}{idx_bracket}` from `{old_disp}` to `{new_disp}`.",
                                snapshot_vars(cur_env, cur_uninit, cur_await),
                                call_stack,
                                [],
                                end_line=stmt_end,
                                flow_phase="BODY_EXECUTE",
                                flow_badge="DP" if is_dp_arr else "UPDATE",
                                timeline_tag="DP State" if is_dp_arr else "DS Update",
                                timeline_detail=f"{arr_name}{idx_bracket} = {new_disp}",
                                jump_summary=f"Updated {arr_name}{idx_bracket} = {new_disp} at Line {ln}",
                                whats_happening=f"Updating `{arr_name}{idx_bracket}`",
                                beginner_note=f"Updated `{arr_name}{idx_bracket}` from `{old_disp}` to `{new_disp}` -> `{arr_name}` is now `{arr_disp}`.",
                                whats_not_happening="Other elements in the array remain unchanged.",
                                changed_variables=[arr_name],
                                call_frames=snapshot_frames(),
                            )
                            ln = stmt_end + 1
                            continue
                    except _SimStaticError as err:
                        add_step(
                            ln,
                            "STEP_ERROR",
                            err.message,
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            flow_phase="TERMINATE",
                            flow_badge="ERR",
                            jump_summary=f"Stopped at Line {ln}: {err.title}",
                            whats_happening=err.title,
                            beginner_note=err.message,
                            whats_not_happening="Subsequent statements do not run after an error.",
                            step_error=err.to_dict(),
                            call_frames=snapshot_frames(),
                        )
                        return True, None

                # H. Increments / compound assignments / plain assignments
                inc_m = inc_dec_re.match(stripped)
                if inc_m:
                    v = inc_m.group(1) or inc_m.group(4)
                    op = inc_m.group(2) or inc_m.group(3)
                    if v in cur_env and isinstance(cur_env[v], (int, float)):
                        cur_env[v] = cur_env[v] + 1 if op == "++" else cur_env[v] - 1
                    add_step(
                        ln,
                        "VARIABLE_ASSIGN",
                        f"Updated `{v}` ({op}).",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ASSIGN",
                        jump_summary=f"Updated {v} at Line {ln}",
                        whats_happening=f"Updating `{v}`",
                        changed_variables=[v],
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                aug_m = aug_re.match(stripped)
                if aug_m:
                    v, op, rhs = aug_m.groups()
                    rval, _ = eval_with_user_calls(rhs, ln, cur_env, cur_uninit, cur_await)
                    if v in cur_env and isinstance(cur_env[v], (int, float)) and isinstance(rval, (int, float)):
                        if op == "+=":
                            cur_env[v] += rval
                        elif op == "-=":
                            cur_env[v] -= rval
                        elif op == "*=":
                            cur_env[v] *= rval
                        elif op == "/=" and rval != 0:
                            cur_env[v] = int(cur_env[v] / rval) if integer_div else cur_env[v] / rval
                    add_step(
                        ln,
                        "VARIABLE_ASSIGN",
                        f"Updated `{v}` via `{op}`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ASSIGN",
                        jump_summary=f"Updated {v} at Line {ln}",
                        whats_happening=f"Updating `{v}`",
                        changed_variables=[v],
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                assign_m = assign_re.match(stripped)
                if assign_m and not stripped.startswith(("if", "else", "for", "while", "switch", "return")):
                    var_name = assign_m.group(1)
                    rhs_expr = assign_m.group(2)
                    try:
                        val = eval_decl_rhs(rhs_expr, ln, cur_env, cur_uninit, cur_await)
                    except _SimStaticError as err:
                        add_step(
                            ln,
                            "STEP_ERROR",
                            err.message,
                            snapshot_vars(cur_env, cur_uninit, cur_await),
                            call_stack,
                            [],
                            end_line=stmt_end,
                            flow_phase="BODY_EXECUTE",
                            flow_badge="ERR",
                            jump_summary=f"Error at Line {ln}: {err.title}",
                            whats_happening=err.title,
                            beginner_note=err.message,
                            whats_not_happening="Assignment failed before storing a result.",
                            step_error=err.to_dict(),
                            call_frames=snapshot_frames(),
                        )
                        ln = stmt_end + 1
                        continue
                    cur_env[var_name] = val
                    cur_uninit.discard(var_name)
                    cur_await.discard(var_name)
                    if owner_obj is not None and var_name in owner_obj.fields:
                        owner_obj.fields[var_name] = val
                    val_disp = _format_display_value(val)
                    add_step(
                        ln,
                        "VARIABLE_ASSIGN",
                        f"Assigned `{var_name} = {val_disp}`.",
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="INITIALIZE" if len(steps) <= 2 else "BODY_EXECUTE",
                        flow_badge="ASSIGN",
                        jump_summary=f"Assigned {var_name} = {val_disp} at Line {ln}",
                        whats_happening=f"Assigning `{var_name}` = `{val_disp}`",
                        beginner_note=f"Evaluated `{rhs_expr}` and stored `{val_disp}` in `{var_name}`.",
                        whats_not_happening="Does not display output until a print call runs.",
                        changed_variables=[var_name],
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue

                if (
                    not stripped.startswith(("if", "else", "for", "while", "switch", "return", "class", "struct", "interface", "function", "fn", "def", "func"))
                    and (
                        find_top_level_assign_eq(stripped) is not None
                        or re.search(r"(?:\+=|-=|\*=|/=)", stripped)
                    )
                ):
                    partial_trace = True
                    err_assign = _SimStaticError(
                        "Unsupported assignment expression",
                        f"Could not statically parse or apply assignment on line {ln}: {stripped}",
                        "Use standard variable declarations, array index updates, or destructuring swaps.",
                        line=ln,
                    )
                    add_step(
                        ln,
                        "STEP_ERROR",
                        err_assign.message,
                        snapshot_vars(cur_env, cur_uninit, cur_await),
                        call_stack,
                        [],
                        end_line=stmt_end,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="ERR",
                        jump_summary=f"Unsupported assignment at Line {ln}",
                        whats_happening=err_assign.title,
                        beginner_note=err_assign.message,
                        whats_not_happening="Skipped assignment because this statement syntax is not statically modeled.",
                        step_error=err_assign.to_dict(),
                        call_frames=snapshot_frames(),
                    )
                    ln = stmt_end + 1
                    continue
                ln = stmt_end + 1
            return False, None

        # 2. Run main() / top-level executable statements / entry function
        top_env: dict[str, Any] = {}
        top_uninit: set[str] = set()
        top_await: set[str] = set()
        def _is_inside_decl_span(ln_no: int) -> bool:
            if any(s <= ln_no <= e for s, e in fn_span_set):
                return True
            return any(c["start_line"] <= ln_no <= c["end_line"] for c in class_registry.values())

        has_top_level_exec = any(
            lines[i - 1].strip()
            and not lines[i - 1].strip().startswith(("//", "/*", "*", "#"))
            and not header_re.match(lines[i - 1])
            and not _is_inside_decl_span(i)
            for i in range(1, len(lines) + 1)
        )
        try:
            if main_fn is not None:
                exec_user_function("main", [], call_line=main_fn["start_line"])
            elif has_top_level_exec:
                cur_top_ln = 1
                while cur_top_ln <= len(lines):
                    if _is_inside_decl_span(cur_top_ln):
                        span_end = max(
                            [e for s, e in fn_span_set if s <= cur_top_ln <= e]
                            + [c["end_line"] for c in class_registry.values() if c["start_line"] <= cur_top_ln <= c["end_line"]]
                        )
                        cur_top_ln = span_end + 1
                        continue
                    next_span_start = min(
                        [s for s, _ in fn_span_set if s > cur_top_ln]
                        + [c["start_line"] for c in class_registry.values() if c["start_line"] > cur_top_ln],
                        default=len(lines) + 1,
                    )
                    exec_range(cur_top_ln, next_span_start - 1, top_env, top_uninit, top_await, "main", [])
                    cur_top_ln = next_span_start
            elif entry_fn is not None and structure_report["topic_classification"] == "Recursion":
                sample_args = [3] if entry_fn["name"] in user_funcs and user_funcs[entry_fn["name"]]["params"] else []
                exec_user_function(entry_fn["name"], sample_args, call_line=entry_fn["start_line"])
            elif entry_fn is not None:
                call_stack = ["<program>", f"{func_name}()"]
                cst_frames.append({"name": func_name, "param_names": user_funcs.get(func_name, {}).get("params", []), "call_expr": f"{func_name}()", "label": f"{func_name}()", "state": "active"})
                add_step(
                    func_line,
                    "FUNCTION_CALL",
                    f"Entered `{func_name}()` execution frame.",
                    {},
                    call_stack,
                    [],
                    flow_phase="FUNCTION_CALL",
                    flow_badge="CALL",
                    jump_summary=f"Starting `{func_name}()` at Line {func_line}",
                    whats_happening=f"Starting Program in `{func_name}()`",
                    beginner_note=f"Execution begins inside `{func_name}()`, setting up its local frame.",
                    whats_not_happening="No statements inside the body have executed yet.",
                    call_frames=snapshot_frames(),
                )
                exec_range(func_line + 1, func_end, top_env, top_uninit, top_await, func_name, user_funcs.get(func_name, {}).get("params", []))
                cst_frames.clear()
            else:
                exec_range(1, len(lines), top_env, top_uninit, top_await, "main", [])
        except _SimulationLimitReached:
            pass
        except _SimStaticError as err:
            err_line = err.line or (steps[-1]["line_number"] if steps else 1)
            add_step(
                err_line,
                "STEP_ERROR",
                err.message,
                snapshot_vars(top_env, top_uninit, top_await),
                call_stack,
                [],
                flow_phase="TERMINATE",
                flow_badge="ERR",
                jump_summary=f"Stopped at Line {err_line} due to {err.title}",
                whats_happening=err.title,
                beginner_note=err.message,
                whats_not_happening="Subsequent statements do not run after an error.",
                step_error=err.to_dict(),
                call_frames=snapshot_frames(),
            )

        if steps and steps[-1]["flow_phase"] != "TERMINATE":
            is_top_script = main_fn is None and has_top_level_exec
            if main_return_line is not None:
                term_line = main_return_line
            elif main_fn is not None:
                term_line = main_fn["end_line"]
            elif entry_fn is not None and not has_top_level_exec:
                term_line = entry_fn["end_line"]
            else:
                term_line = max(last_exec_line, steps[-1]["line_number"])
            term_line = max(1, min(term_line, max(len(lines), 1)))
            term_vars = snapshot_vars(top_env, top_uninit, top_await)
            if not term_vars and steps:
                term_vars = dict(steps[-1]["variables"])
            end_frame_lbl = "<script> finished" if is_top_script else f"{func_name}() finished"
            add_step(
                term_line,
                "RETURN",
                "Program execution completed cleanly.",
                term_vars,
                ["<program>"],
                [],
                flow_phase="TERMINATE",
                flow_badge="END",
                jump_summary=f"Program finished at Line {term_line} -> End of trace",
                whats_happening="Program Execution Complete",
                beginner_note=(
                    "Trace reached the end, though exact input-dependent outputs wait on Program Input (`stdin`)."
                    if needs_input
                    else (
                        "Script finished executing all top-level statements cleanly."
                        if is_top_script
                        else "Execution reached the end of the program cleanly and exited."
                    )
                ),
                whats_not_happening="No further statements remain to execute.",
                call_frames=[{"depth": 0, "label": end_frame_lbl, "state": "returning"}],
            )

    _finalize_next_lines(steps)
    return {
        "status": "ok",
        "language": language,
        "final_output": "".join(stdout_chunks),
        "total_steps": len(steps),
        "truncated": truncated,
        "incomplete_output": incomplete_output,
        "partial_trace": partial_trace,
        "needs_input": needs_input,
        "input_prompts": input_prompts,
        "stdin_used": stdin_input,
        "errors_and_hints": errors_and_hints,
        "steps": steps,
        "code_structure_report": structure_report,
    }


def simulate_code_execution(
    source_code: str,
    language: str = "python",
    stdin_input: str = "",
) -> dict[str, Any]:
    """Run deterministic Python AST execution tracing, or static-only analysis for non-Python languages."""
    lang = language.strip().lower()
    exec_supported = lang in SIMULATION_SUPPORTED_LANGUAGES
    supported_exec_langs = sorted(SIMULATION_SUPPORTED_LANGUAGES)
    analysis = analyze_source_code(source_code, language=lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        return {
            "status": "error",
            "execution_supported": exec_supported,
            "supported_execution_languages": supported_exec_langs,
            "language": lang,
            "status_message": analysis["message"],
            "message": analysis["message"],
            "line": analysis["line"],
            "final_output": "",
            "stdout_snapshot": "",
            "total_steps": 0,
            "truncated": False,
            "incomplete_output": False,
            "partial_trace": False,
            "needs_input": False,
            "input_prompts": [],
            "stdin_used": stdin_input,
            "errors_and_hints": [],
            "steps": [],
            "detected_topic": None,
            "code_structure_report": None,
        }

    if not exec_supported:
        report = extract_multilang_evidence(source_code, language=lang)
        if report["status"] != "ok":
            return {
                "status": "error",
                "execution_supported": False,
                "supported_execution_languages": supported_exec_langs,
                "language": lang,
                "status_message": report["message"],
                "message": report["message"],
                "line": report["line"],
                "final_output": "",
                "stdout_snapshot": "",
                "total_steps": 0,
                "truncated": False,
                "incomplete_output": False,
                "partial_trace": False,
                "needs_input": False,
                "input_prompts": [],
                "stdin_used": stdin_input,
                "errors_and_hints": [],
                "steps": [],
                "detected_topic": None,
                "code_structure_report": None,
            }

        structure_report = _build_multilang_structure_report(source_code, lang, report["evidence"])
        from app.analyzers.code_optimizer import _detect_topic_signals

        topic_name, _, _ = _detect_topic_signals(
            source_code,
            lang,
            loops_count=len(structure_report.get("loops", [])),
            has_recursion=structure_report.get("topic_classification") == "Recursion",
            has_oop=structure_report.get("topic_classification") == "OOP & Polymorphism",
            has_linked_list=structure_report.get("topic_classification") == "Linked List Traversal",
        )
        structure_report["detected_topic"] = topic_name
        lang_label = _LANG_DISPLAY_NAMES.get(lang, lang.capitalize())
        return {
            "status": "static_only",
            "execution_supported": False,
            "supported_execution_languages": supported_exec_langs,
            "language": lang,
            "status_message": (
                f"Static analysis, Big-O complexity, optimization, and logic probes are available for {lang_label}. "
                "Step-by-step execution and console output tracing are scoped to Python."
            ),
            "final_output": "",
            "stdout_snapshot": "",
            "total_steps": 0,
            "truncated": False,
            "incomplete_output": False,
            "partial_trace": False,
            "needs_input": False,
            "input_prompts": [],
            "stdin_used": stdin_input,
            "errors_and_hints": [],
            "steps": [],
            "detected_topic": topic_name,
            "code_structure_report": structure_report,
        }

    tree: ast.Module = analysis["tree"]
    structure_report = _extract_python_structure_report(tree, analysis["lines"])
    from app.analyzers.code_optimizer import _detect_topic_signals

    py_topic, _, _ = _detect_topic_signals(
        source_code,
        "python",
        loops_count=len(structure_report.get("loops", [])),
        has_recursion=structure_report.get("topic_classification") == "Recursion",
        has_oop=structure_report.get("topic_classification") == "OOP & Polymorphism",
        has_linked_list=structure_report.get("topic_classification") == "Linked List Traversal",
    )
    structure_report["detected_topic"] = py_topic
    simulator = _PythonAstSimulator(stdin_input=stdin_input)
    try:
        simulator.run(tree)
    except ValueError as exc:
        _finalize_next_lines(simulator.steps)
        stdout_text = "".join(simulator.stdout_chunks)
        return {
            "status": "error",
            "execution_supported": True,
            "supported_execution_languages": supported_exec_langs,
            "language": "python",
            "status_message": str(exc),
            "message": str(exc),
            "line": None,
            "final_output": stdout_text,
            "stdout_snapshot": stdout_text,
            "total_steps": len(simulator.steps),
            "truncated": simulator.truncated,
            "incomplete_output": simulator.incomplete_output,
            "partial_trace": simulator.partial_trace,
            "needs_input": simulator.needs_input,
            "input_prompts": simulator.input_prompts,
            "stdin_used": stdin_input,
            "errors_and_hints": simulator.errors_and_hints,
            "steps": simulator.steps,
            "detected_topic": py_topic,
            "code_structure_report": structure_report,
        }

    _finalize_next_lines(simulator.steps)
    if simulator.has_runtime_error:
        py_status = "error"
    elif simulator.partial_trace or simulator.incomplete_output:
        py_status = "partial"
    elif simulator.needs_input:
        py_status = "needs_input"
    else:
        py_status = "ok"

    stdout_text = "".join(simulator.stdout_chunks)
    return {
        "status": py_status,
        "execution_supported": True,
        "supported_execution_languages": supported_exec_langs,
        "language": "python",
        "status_message": "",
        "final_output": stdout_text,
        "stdout_snapshot": stdout_text,
        "total_steps": len(simulator.steps),
        "truncated": simulator.truncated,
        "incomplete_output": simulator.incomplete_output,
        "partial_trace": simulator.partial_trace,
        "needs_input": simulator.needs_input,
        "input_prompts": simulator.input_prompts,
        "stdin_used": stdin_input,
        "errors_and_hints": simulator.errors_and_hints,
        "steps": simulator.steps,
        "detected_topic": py_topic,
        "code_structure_report": structure_report,
    }
