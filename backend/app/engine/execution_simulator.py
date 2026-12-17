import ast
import re
from typing import Any, Final

from app.analyzers.multilang_analyzer import analyze_source_code, extract_multilang_evidence

MAX_SIMULATION_STEPS: Final[int] = 250
MAX_SIM_CALL_DEPTH: Final[int] = 25

_PROCESS_META: Final[dict[str, tuple[str, str]]] = {
    "FUNCTION_DEF": ("Function Def", "purple"),
    "FUNCTION_CALL": ("Function Call", "purple"),
    "CONDITION_TRUE": ("Condition -> True", "amber"),
    "CONDITION_FALSE": ("Condition -> False", "red"),
    "LOOP_ITERATION": ("Loop Iteration", "cyan"),
    "VARIABLE_ASSIGN": ("Variable Assign", "blue"),
    "POINTER_ADVANCE": ("Pointer Advance", "emerald"),
    "CONSOLE_OUTPUT": ("Console Output", "green"),
    "RETURN": ("Return", "pink"),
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


def _format_value(val: Any) -> str:
    if isinstance(val, _SimInstance):
        return val.format_short()
    if isinstance(val, _SimClass):
        return f"<class {val.name}>"
    if isinstance(val, _SimFunction):
        return f"<fn {val.node.name}>"
    if isinstance(val, list):
        return "[" + ", ".join(_format_value(v) for v in val[:8]) + ("]" if len(val) <= 8 else ", ...]")
    if isinstance(val, tuple):
        return "(" + ", ".join(_format_value(v) for v in val[:8]) + ")"
    return repr(val)


def _extract_python_structure_report(tree: ast.Module, lines: list[str]) -> dict[str, Any]:
    """Extract initializations, functions, loops, conditions, and topic classification."""
    initializations: list[dict[str, Any]] = []
    functions: list[dict[str, Any]] = []
    loops: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []

    has_linked_list = False
    has_recursion = False
    has_binary_search = False
    has_sort = False

    def _snippet(lineno: int) -> str:
        return lines[lineno - 1].strip() if 1 <= lineno <= len(lines) else ""

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            params = [arg.arg for arg in node.args.args]
            functions.append(
                {
                    "name": node.name,
                    "parameters": params,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                }
            )
            # Check direct recursion inside body.
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id == node.name
                ):
                    has_recursion = True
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

    if has_linked_list:
        topic = "Linked List Traversal"
    elif has_recursion:
        topic = "Recursion"
    elif has_binary_search or has_sort or len(loops) >= 2:
        topic = "Searching / Sorting"
    elif loops or conditions:
        topic = "Iterative Control Flow"
    else:
        topic = "Functions & Expressions"

    initializations.sort(key=lambda item: item["line"])
    functions.sort(key=lambda item: item["start_line"])
    loops.sort(key=lambda item: item["start_line"])
    conditions.sort(key=lambda item: item["start_line"])

    return {
        "topic_classification": topic,
        "initializations": initializations[:12],
        "functions": functions,
        "loops": loops,
        "conditions": conditions,
    }


def _finalize_next_lines(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Populate `next_line_number` from consecutive steps and None on program end."""
    for idx, step in enumerate(steps):
        if idx + 1 < len(steps):
            step["next_line_number"] = steps[idx + 1]["line_number"]
        else:
            step["next_line_number"] = None
    return steps


class _PythonAstSimulator:
    """Bounded, side-effect-free Python AST execution tracer."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []
        self.stdout_chunks: list[str] = []
        self.truncated = False
        self.next_obj_id = 1
        self.globals: dict[str, Any] = {}
        self.call_stack: list[str] = ["<module>"]
        self.active_fn_names: list[str] = []

    def _snapshot_variables(self, env: dict[str, Any]) -> dict[str, str]:
        visible: dict[str, str] = {}
        for name, val in env.items():
            if name.startswith("__") or isinstance(val, (_SimClass, _SimFunction)):
                continue
            visible[name] = _format_value(val)
        return visible

    def _build_linked_list_nodes(self, env: dict[str, Any]) -> list[dict[str, Any]]:
        """Build visual node chain + pointer labels if any _SimInstance uses `next`."""
        heads: list[tuple[str, _SimInstance]] = [
            (k, v) for k, v in env.items() if isinstance(v, _SimInstance)
        ]
        if not heads:
            return []

        _, root = next(
            ((k, v) for k, v in heads if k == "head"),
            heads[0],
        )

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

    def _emit(
        self,
        line_number: int,
        process_type: str,
        explanation: str,
        env: dict[str, Any],
        *,
        flow_phase: str,
        flow_badge: str,
        jump_summary: str,
        condition_expression: str | None = None,
        condition_result: str | None = None,
        color_override: str | None = None,
    ) -> None:
        if len(self.steps) >= MAX_SIMULATION_STEPS:
            self.truncated = True
            raise _SimulationLimitReached()

        label, default_color = _PROCESS_META[process_type]
        self.steps.append(
            {
                "step_number": len(self.steps) + 1,
                "line_number": max(1, line_number),
                "next_line_number": None,
                "process_type": process_type,
                "process_label": label,
                "color_token": color_override or default_color,
                "flow_phase": flow_phase,
                "flow_badge": flow_badge,
                "condition_expression": condition_expression,
                "condition_result": condition_result,
                "jump_summary": jump_summary,
                "explanation": explanation,
                "variables": self._snapshot_variables(env),
                "call_stack": list(self.call_stack),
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
                    parts.append(str(self._eval_expr(val.value, env)))
            return "".join(parts)
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            if node.id in self.globals:
                return self.globals[node.id]
            raise ValueError(f"Undefined variable '{node.id}' at line {node.lineno}.")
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
                    raise ValueError(
                        f"'{owner.class_name}' object has no attribute '{node.attr}' at line {node.lineno}."
                    )
                return owner.attrs[node.attr]
            if owner is None:
                raise ValueError(
                    f"AttributeError: 'NoneType' object has no attribute '{node.attr}' at line {node.lineno}."
                )
            raise ValueError(f"Unsupported attribute access '.{node.attr}' at line {node.lineno}.")
        if isinstance(node, ast.Subscript):
            target = self._eval_expr(node.value, env)
            if isinstance(node.slice, ast.Slice):
                lower = self._eval_expr(node.slice.lower, env) if node.slice.lower else None
                upper = self._eval_expr(node.slice.upper, env) if node.slice.upper else None
                step = self._eval_expr(node.slice.step, env) if node.slice.step else None
                return target[lower:upper:step]
            idx = self._eval_expr(node.slice, env)
            return target[idx]
        if isinstance(node, ast.UnaryOp):
            operand = self._eval_expr(node.operand, env)
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.Not):
                return not operand
        if isinstance(node, ast.BinOp):
            left = self._eval_expr(node.left, env)
            right = self._eval_expr(node.right, env)
            return self._apply_binop(node.op, left, right)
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
                if not self._apply_cmp(op, left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call):
            return self._eval_call(node, env)
        if isinstance(node, ast.IfExp):
            cond = self._eval_expr(node.test, env)
            return self._eval_expr(node.body if cond else node.orelse, env)
        raise ValueError(f"Unsupported expression '{type(node).__name__}' at line {node.lineno}.")

    @staticmethod
    def _apply_binop(op: ast.operator, left: Any, right: Any) -> Any:
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        if isinstance(op, ast.Div):
            return left / right
        if isinstance(op, ast.FloorDiv):
            return left // right
        if isinstance(op, ast.Mod):
            return left % right
        raise ValueError(f"Unsupported binary operator {type(op).__name__}.")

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
        raise ValueError(f"Unsupported comparison {type(op).__name__}.")

    def _eval_call(self, node: ast.Call, env: dict[str, Any]) -> Any:
        if not isinstance(node.func, ast.Name):
            raise ValueError(f"Unsupported call target at line {node.lineno}.")
        fn_name = node.func.id
        args = [self._eval_expr(arg, env) for arg in node.args]

        if fn_name == "print":
            rendered = " ".join(
                el if isinstance(el, str) else _format_value(el) for el in args
            )
            self.stdout_chunks.append(f"{rendered}\n")
            self._emit(
                node.lineno,
                "CONSOLE_OUTPUT",
                f"Printed `{rendered}` to stdout.",
                env,
                flow_phase="BODY_EXECUTE",
                flow_badge="CONSOLE OUTPUT",
                jump_summary=f"Printed '{rendered}' at Line {node.lineno}",
            )
            return None
        if fn_name == "len":
            return len(args[0])
        if fn_name == "range":
            return list(range(*args))
        if fn_name == "int":
            return int(args[0])
        if fn_name == "str":
            return str(args[0])
        if fn_name == "float":
            return float(args[0])
        if fn_name == "bool":
            return bool(args[0])
        if fn_name == "min":
            return min(*args) if len(args) > 1 else min(args[0])
        if fn_name == "max":
            return max(*args) if len(args) > 1 else max(args[0])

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
        raise ValueError(f"Unknown callable '{fn_name}' at line {node.lineno}.")

    def _call_ast_function(
        self,
        func_node: ast.FunctionDef,
        args: list[Any],
        closure_env: dict[str, Any],
        call_line: int,
        emit_call: bool = True,
    ) -> Any:
        if len(self.call_stack) >= MAX_SIM_CALL_DEPTH:
            raise ValueError("Maximum simulated call stack depth exceeded.")

        local_env: dict[str, Any] = dict(closure_env)
        param_names = [arg.arg for arg in func_node.args.args]
        bound_pairs: list[str] = []
        for idx, pname in enumerate(param_names):
            val = args[idx] if idx < len(args) else None
            local_env[pname] = val
            if pname != "self":
                bound_pairs.append(f"{pname}={_format_value(val)}")

        is_recursive = func_node.name in self.active_fn_names
        frame_label = f"{func_node.name}({', '.join(bound_pairs)})"
        self.call_stack.append(frame_label)
        self.active_fn_names.append(func_node.name)

        if emit_call:
            phase = "RECURSIVE_CALL" if is_recursive else "FUNCTION_CALL"
            badge = "RECURSIVE CALL" if is_recursive else "FUNCTION CALL"
            self._emit(
                func_node.lineno,
                "FUNCTION_CALL",
                f"Entered `{frame_label}` from line {call_line}.",
                local_env,
                flow_phase=phase,
                flow_badge=badge,
                jump_summary=f"Line {call_line} -> Entering {frame_label} at Line {func_node.lineno}",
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
                    flow_badge="RETURN VALUE",
                    jump_summary=f"Completed {func_node.name} at Line {end_ln} -> Returning None",
                )
        except _ReturnSignal as sig:
            ret_val = sig.value
        finally:
            self.active_fn_names.pop()
            self.call_stack.pop()
        return ret_val

    def _exec_assign_target(self, target: ast.expr, value: Any, env: dict[str, Any]) -> tuple[bool, str]:
        if isinstance(target, ast.Name):
            env[target.id] = value
            return False, target.id
        if isinstance(target, (ast.Tuple, ast.List)):
            if not isinstance(value, (tuple, list)) or len(target.elts) != len(value):
                raise ValueError("Unpacking assignment length mismatch.")
            labels: list[str] = []
            for sub_target, sub_val in zip(target.elts, value):
                _, sub_lbl = self._exec_assign_target(sub_target, sub_val, env)
                labels.append(sub_lbl)
            return False, ", ".join(labels)
        if isinstance(target, ast.Subscript):
            container = self._eval_expr(target.value, env)
            index = self._eval_expr(target.slice, env)
            container[index] = value
            return False, f"{ast.unparse(target)}"
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            owner = env.get(target.value.id, self.globals.get(target.value.id))
            if not isinstance(owner, _SimInstance):
                raise ValueError(f"Cannot assign attribute '.{target.attr}' on non-instance.")
            owner.attrs[target.attr] = value
            return True, f"{target.value.id}.{target.attr}"
        raise ValueError("Unsupported assignment target.")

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
        if isinstance(stmt, ast.ClassDef):
            methods = {
                item.name: item
                for item in stmt.body
                if isinstance(item, ast.FunctionDef)
            }
            env[stmt.name] = _SimClass(stmt.name, methods)
            return

        if isinstance(stmt, ast.FunctionDef):
            env[stmt.name] = _SimFunction(stmt, env)
            self._emit(
                stmt.lineno,
                "FUNCTION_DEF",
                f"Registered function `{stmt.name}`.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="START / INIT",
                jump_summary=f"Defined {stmt.name} at Line {stmt.lineno}",
            )
            return

        if isinstance(stmt, ast.Assign):
            val = self._eval_expr(stmt.value, env)
            for target in stmt.targets:
                _, label = self._exec_assign_target(target, val, env)
                if self._is_pointer_advance(target, stmt.value):
                    self._emit(
                        stmt.lineno,
                        "POINTER_ADVANCE",
                        f"Advanced pointer `{label}` to `{_format_value(val)}`.",
                        env,
                        flow_phase="BODY_EXECUTE",
                        flow_badge="POINTER ADVANCE",
                        jump_summary=f"Updated {label} -> {_format_value(val)} at Line {stmt.lineno}",
                    )
                else:
                    is_init = len(self.call_stack) == 1 or len(self.steps) <= 3
                    self._emit(
                        stmt.lineno,
                        "VARIABLE_ASSIGN",
                        f"Assigned `{label} = {_format_value(val)}`.",
                        env,
                        flow_phase="INITIALIZE" if is_init else "BODY_EXECUTE",
                        flow_badge="START / INIT" if is_init else "VARIABLE ASSIGN",
                        jump_summary=f"Assigned {label} = {_format_value(val)} at Line {stmt.lineno}",
                    )
            return

        if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            val = self._eval_expr(stmt.value, env)
            _, label = self._exec_assign_target(stmt.target, val, env)
            self._emit(
                stmt.lineno,
                "VARIABLE_ASSIGN",
                f"Assigned `{label} = {_format_value(val)}`.",
                env,
                flow_phase="INITIALIZE",
                flow_badge="START / INIT",
                jump_summary=f"Assigned {label} = {_format_value(val)} at Line {stmt.lineno}",
            )
            return

        if isinstance(stmt, ast.AugAssign):
            cur = self._eval_expr(stmt.target, env)  # type: ignore[arg-type]
            rhs = self._eval_expr(stmt.value, env)
            new_val = self._apply_binop(stmt.op, cur, rhs)
            _, label = self._exec_assign_target(stmt.target, new_val, env)
            self._emit(
                stmt.lineno,
                "VARIABLE_ASSIGN",
                f"Updated `{label}` to `{_format_value(new_val)}`.",
                env,
                flow_phase="BODY_EXECUTE",
                flow_badge="VARIABLE UPDATE",
                jump_summary=f"Updated {label} = {_format_value(new_val)} at Line {stmt.lineno}",
            )
            return

        if isinstance(stmt, ast.Expr):
            self._eval_expr(stmt.value, env)
            return

        if isinstance(stmt, ast.If):
            cond = bool(self._eval_expr(stmt.test, env))
            cond_src = ast.unparse(stmt.test)
            next_ln = (
                stmt.body[0].lineno
                if cond and stmt.body
                else stmt.orelse[0].lineno
                if (not cond and stmt.orelse)
                else (stmt.end_lineno or stmt.lineno)
            )
            self._emit(
                stmt.lineno,
                "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                f"Branch condition `{cond_src}` evaluated to `{cond}`.",
                env,
                flow_phase="CONDITION_EVAL",
                flow_badge="CONDITION CHECK",
                condition_expression=cond_src,
                condition_result="TRUE" if cond else "FALSE",
                jump_summary=(
                    f"Condition `{cond_src}` is {'True' if cond else 'False'} -> Jumping to Line {next_ln}"
                ),
            )
            branch = stmt.body if cond else stmt.orelse
            for sub in branch:
                self._exec_stmt(sub, env)
            return

        if isinstance(stmt, ast.While):
            cond_src = ast.unparse(stmt.test)
            while True:
                cond = bool(self._eval_expr(stmt.test, env))
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                self._emit(
                    stmt.lineno,
                    "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                    f"Loop condition `{cond_src}` evaluated to `{cond}`.",
                    env,
                    flow_phase="CONDITION_EVAL",
                    flow_badge="CONDITION CHECK",
                    condition_expression=cond_src,
                    condition_result="TRUE" if cond else "FALSE",
                    jump_summary=(
                        f"Condition True -> Entering loop body at Line {body_start}"
                        if cond
                        else f"Condition False -> Exiting loop at Line {stmt.lineno}"
                    ),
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
                        flow_badge=f"LOOP BACK -> L{stmt.lineno}",
                        jump_summary=f"Continue at Line {last_ln} -> Looping back to condition at Line {stmt.lineno}",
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
                    flow_badge=f"LOOP BACK -> L{stmt.lineno}",
                    jump_summary=f"End of loop body at Line {last_ln} -> Looping back to condition at Line {stmt.lineno}",
                )
            return

        if isinstance(stmt, ast.For):
            iterable = self._eval_expr(stmt.iter, env)
            target_name = stmt.target.id if isinstance(stmt.target, ast.Name) else "item"
            iter_src = f"{target_name} in {ast.unparse(stmt.iter)}"
            for item in iterable:
                env[target_name] = item
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                self._emit(
                    stmt.lineno,
                    "LOOP_ITERATION",
                    f"Loop iteration with `{target_name} = {_format_value(item)}`.",
                    env,
                    flow_phase="CONDITION_EVAL",
                    flow_badge="LOOP CHECK",
                    condition_expression=iter_src,
                    condition_result="TRUE",
                    jump_summary=f"Next item {target_name}={_format_value(item)} -> Entering body at Line {body_start}",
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
                    flow_badge=f"LOOP BACK -> L{stmt.lineno}",
                    jump_summary=f"End of loop body at Line {last_ln} -> Looping back to Line {stmt.lineno}",
                )
            self._emit(
                stmt.lineno,
                "CONDITION_FALSE",
                f"Loop `{iter_src}` exhausted all items.",
                env,
                flow_phase="CONDITION_EVAL",
                flow_badge="LOOP EXIT",
                condition_expression=iter_src,
                condition_result="FALSE",
                jump_summary=f"Loop `{iter_src}` complete -> Exiting loop at Line {stmt.lineno}",
            )
            return

        if isinstance(stmt, ast.Return):
            val = self._eval_expr(stmt.value, env) if stmt.value is not None else None
            self._emit(
                stmt.lineno,
                "RETURN",
                f"Returned `{_format_value(val)}`.",
                env,
                flow_phase="RETURN",
                flow_badge="RETURN VALUE",
                jump_summary=f"Returning {_format_value(val)} from Line {stmt.lineno}",
            )
            raise _ReturnSignal(val)

        if isinstance(stmt, ast.Break):
            raise _BreakSignal()
        if isinstance(stmt, ast.Continue):
            raise _ContinueSignal()
        if isinstance(stmt, ast.Pass):
            return

    def _run_default_demo_call_if_needed(self, tree: ast.Module) -> None:
        """If module only defined functions/classes with no top-level execution, invoke a sample call."""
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
            node_cls = next(
                (v for v in self.globals.values() if isinstance(v, _SimClass)),
                None,
            )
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
                self._emit(
                    last_line,
                    "RETURN",
                    "Program execution completed cleanly.",
                    self.globals,
                    flow_phase="TERMINATE",
                    flow_badge="PROGRAM END",
                    jump_summary="Program finished -> End of trace",
                )
        except _SimulationLimitReached:
            return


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
    conditions: list[dict[str, Any]] = []
    init_re = re.compile(
        r"^\s*(?:struct\s+\w+\*?|int|size_t|Node\*?|let(?:\s+mut)?|var|const|auto)?\s*([A-Za-z_]\w*)\s*(?::=|=)\s*.+"
    )
    cond_re = re.compile(r"^\s*(?:else\s+)?if\s*\((.+)\)|^\s*(?:else\s+)?if\s+(.+?)\s*\{")

    for idx, line in enumerate(lines, start=1):
        im = init_re.match(line)
        if im and not line.strip().startswith(("if", "while", "for")):
            initializations.append(
                {"line": idx, "variables": [im.group(1)], "snippet": line.strip()}
            )
        cm = cond_re.match(line)
        if cm:
            expr = (cm.group(1) or cm.group(2) or "").strip()
            conditions.append({"expression": expr, "start_line": idx, "end_line": idx})

    lowered = source_code.lower()
    if traversals:
        topic = "Linked List Traversal"
    elif funcs and any(re.search(rf"\b{re.escape(f['name'])}\s*\(", "\n".join(lines[f["start_line"]:f["end_line"]])) for f in funcs):
        topic = "Recursion"
    elif "binary" in lowered or ("low" in lowered and "high" in lowered and "mid" in lowered) or "sort" in lowered or len(loops) >= 2:
        topic = "Searching / Sorting"
    elif loops or conditions:
        topic = "Iterative Control Flow"
    else:
        topic = "Functions & Expressions"

    return {
        "topic_classification": topic,
        "initializations": initializations[:12],
        "functions": [
            {
                "name": f["name"],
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


def _unescape_literal(raw: str) -> str:
    """Decode common escape sequences in a quoted literal safely without eval."""
    return (
        raw.replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\r", "\r")
        .replace('\\"', '"')
        .replace("\\'", "'")
        .replace("\\\\", "\\")
    )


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


def _eval_simple_multilang_expr(expr: str, env: dict[str, Any]) -> Any:
    """Safely evaluate basic literals, env variables, and + - * / expressions without eval."""
    text = expr.strip().rstrip(";").strip()
    if not text:
        return ""
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        return _unescape_literal(text[1:-1])
    if text.startswith("`") and text.endswith("`"):
        inner = text[1:-1]
        return re.sub(
            r"\$\{([A-Za-z_]\w*)\}",
            lambda m: str(env.get(m.group(1), m.group(0))),
            inner,
        )
    if text in {"true", "True"}:
        return True
    if text in {"false", "False"}:
        return False
    if text in {"null", "NULL", "nullptr", "nil", "None"}:
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    if text in env:
        return env[text]

    # Simple binary arithmetic or string concatenation (`a + b`, `x * 2`).
    for op in ("+", "-", "*", "/", "%"):
        parts = _split_binary_outside_quotes(text, op)
        if parts is not None:
            lhs = _eval_simple_multilang_expr(parts[0], env)
            rhs = _eval_simple_multilang_expr(parts[1], env)
            if op == "+":
                if isinstance(lhs, str) or isinstance(rhs, str):
                    return f"{'' if lhs is None else lhs}{'' if rhs is None else rhs}"
                if isinstance(lhs, (int, float)) and isinstance(rhs, (int, float)):
                    return lhs + rhs
            elif isinstance(lhs, (int, float)) and isinstance(rhs, (int, float)):
                if op == "-":
                    return lhs - rhs
                if op == "*":
                    return lhs * rhs
                if op == "/" and rhs != 0:
                    return lhs // rhs if isinstance(lhs, int) and isinstance(rhs, int) else lhs / rhs
                if op == "%" and rhs != 0:
                    return lhs % rhs
    return text


def _split_binary_outside_quotes(text: str, op: str) -> tuple[str, str] | None:
    quote: str | None = None
    depth = 0
    escaped = False
    for idx, ch in enumerate(text):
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
        if ch in ("(", "[", "{"):
            depth += 1
        elif ch in (")", "]", "}"):
            depth = max(0, depth - 1)
        elif depth == 0 and ch == op and idx > 0:
            left = text[:idx].strip()
            right = text[idx + 1 :].strip()
            if left and right:
                return left, right
    return None


def _eval_simple_multilang_condition(cond: str, env: dict[str, Any]) -> bool | None:
    for op in ("===", "!==", "==", "!=", "<=", ">=", "<", ">"):
        idx = cond.find(op)
        if idx > 0:
            left = _eval_simple_multilang_expr(cond[:idx], env)
            right = _eval_simple_multilang_expr(cond[idx + len(op) :], env)
            try:
                if op in {"==", "==="}:
                    return left == right
                if op in {"!=", "!=="}:
                    return left != right
                if op == "<=":
                    return left <= right
                if op == ">=":
                    return left >= right
                if op == "<":
                    return left < right
                if op == ">":
                    return left > right
            except TypeError:
                return None
    val = _eval_simple_multilang_expr(cond, env)
    if isinstance(val, bool):
        return val
    return None


def _extract_multilang_print_output(line: str, env: dict[str, Any]) -> str | None:
    """Extract simulated console text from C/C++/Java/JS/TS/Rust/Go print statements."""
    stripped = line.strip()
    if not stripped or stripped.startswith(("//", "/*", "*")):
        return None

    # C printf(...) and Go fmt.Print / fmt.Printf(...)
    m = re.search(r"\b(?:printf|fmt\.Printf?)\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        if not args:
            return None
        fmt_val = str(_eval_simple_multilang_expr(args[0], env))
        if len(args) > 1 and "%" in fmt_val:
            idx = 1
            def _sub_fmt(_match: re.Match[str]) -> str:
                nonlocal idx
                if idx < len(args):
                    val = _eval_simple_multilang_expr(args[idx], env)
                    idx += 1
                    return str(val)
                return _match.group(0)
            return re.sub(r"%(?:d|i|u|ld|lld|f|lf|s|c)", _sub_fmt, fmt_val)
        if len(args) == 1:
            return fmt_val
        return " ".join(str(_eval_simple_multilang_expr(a, env)) for a in args)

    # C puts(...)
    m = re.search(r"\bputs\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        text = str(_eval_simple_multilang_expr(args[0], env)) if args else ""
        return f"{text}\n"

    # C++ std::cout << ... << std::endl;
    if re.search(r"\b(?:std::)?cout\s*<<", stripped):
        rhs = re.split(r"\b(?:std::)?cout\s*<<", stripped, maxsplit=1)[1].rstrip(";").strip()
        chunks = [c.strip() for c in rhs.split("<<") if c.strip()]
        out_parts: list[str] = []
        for chunk in chunks:
            if chunk in {"endl", "std::endl"}:
                out_parts.append("\n")
            else:
                out_parts.append(str(_eval_simple_multilang_expr(chunk, env)))
        return "".join(out_parts)

    # Java System.out.println / System.out.print
    m = re.search(r"\bSystem\.out\.(println|print)\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        is_ln = m.group(1) == "println"
        args = _split_top_level_args(m.group(2))
        text = str(_eval_simple_multilang_expr(args[0], env)) if args else ""
        return f"{text}\n" if is_ln else text

    # JS / TS console.log(...)
    m = re.search(r"\bconsole\.log\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        rendered = " ".join(str(_eval_simple_multilang_expr(a, env)) for a in args)
        return f"{rendered}\n"

    # Rust println!(...) / print!(...)
    m = re.search(r"\b(println|print)!\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        is_ln = m.group(1) == "println"
        args = _split_top_level_args(m.group(2))
        if not args:
            return "\n" if is_ln else ""
        fmt_val = str(_eval_simple_multilang_expr(args[0], env))
        if len(args) > 1 and "{}" in fmt_val:
            idx = 1
            def _sub_rust(_match: re.Match[str]) -> str:
                nonlocal idx
                if idx < len(args):
                    val = _eval_simple_multilang_expr(args[idx], env)
                    idx += 1
                    return str(val)
                return _match.group(0)
            fmt_val = re.sub(r"\{[^}]*\}", _sub_rust, fmt_val)
        return f"{fmt_val}\n" if is_ln else fmt_val

    # Go fmt.Println(...)
    m = re.search(r"\bfmt\.Println\s*\((.*)\)\s*;?\s*$", stripped)
    if m:
        args = _split_top_level_args(m.group(1))
        rendered = " ".join(str(_eval_simple_multilang_expr(a, env)) for a in args)
        return f"{rendered}\n"

    return None


def _simulate_multilang_cst(source_code: str, language: str) -> dict[str, Any]:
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
            "steps": [],
            "code_structure_report": None,
        }

    lines = source_code.splitlines()
    evidence = report["evidence"]
    structure_report = _build_multilang_structure_report(source_code, language, evidence)
    steps: list[dict[str, Any]] = []
    stdout_chunks: list[str] = []

    def add_step(
        line_no: int,
        ptype: str,
        explanation: str,
        variables: dict[str, str],
        call_stack: list[str],
        ll_nodes: list[dict[str, Any]],
        *,
        flow_phase: str,
        flow_badge: str,
        jump_summary: str,
        condition_expression: str | None = None,
        condition_result: str | None = None,
    ) -> None:
        if len(steps) >= MAX_SIMULATION_STEPS:
            return
        label, color = _PROCESS_META[ptype]
        steps.append(
            {
                "step_number": len(steps) + 1,
                "line_number": max(1, min(line_no, max(len(lines), 1))),
                "next_line_number": None,
                "process_type": ptype,
                "process_label": label,
                "color_token": color,
                "flow_phase": flow_phase,
                "flow_badge": flow_badge,
                "condition_expression": condition_expression,
                "condition_result": condition_result,
                "jump_summary": jump_summary,
                "explanation": explanation,
                "variables": dict(variables),
                "call_stack": list(call_stack),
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

    if traversals or loops or structure_report["topic_classification"] == "Recursion":
        if funcs:
            add_step(
                funcs[0]["start_line"],
                "FUNCTION_DEF",
                f"Defined `{funcs[0]['name']}` in {language}.",
                {},
                ["<program>"],
                [],
                flow_phase="INITIALIZE",
                flow_badge="START / INIT",
                jump_summary=f"Registered {funcs[0]['name']} at Line {funcs[0]['start_line']}",
            )

    if traversals:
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
            flow_badge="FUNCTION CALL",
            jump_summary=f"Entering {func_name}(head=Node(10)) at Line {func_line} -> Line {init_line}",
        )
        add_step(
            init_line,
            "VARIABLE_ASSIGN",
            f"Initialized `{ptr} = head` pointing to `Node(10)`.",
            variables,
            call_stack,
            nodes_at_10,
            flow_phase="INITIALIZE",
            flow_badge="START / INIT",
            jump_summary=f"Initialized {ptr} = head at Line {init_line} -> Checking loop at Line {start_ln}",
        )
        print_line = next(
            (
                ln
                for ln in range(start_ln, end_ln + 1)
                if re.search(r"\b(printf|cout|println|console\.log)\b", lines[ln - 1])
            ),
            min(start_ln + 1, end_ln),
        )
        advance_line = next(
            (
                ln
                for ln in range(start_ln, end_ln + 1)
                if re.search(rf"\b{re.escape(ptr)}\s*=", lines[ln - 1])
            ),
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
            flow_badge="CONDITION CHECK",
            condition_expression=cond_text,
            condition_result="TRUE",
            jump_summary=f"Condition True -> Entering loop body at Line {print_line}",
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
            flow_badge="CONSOLE OUTPUT",
            jump_summary=f"Printed 10 at Line {print_line} -> Advancing pointer at Line {advance_line}",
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
                flow_badge="POINTER ADVANCE",
                jump_summary=f"Advanced {ptr} -> Node(20) at Line {advance_line}",
            )
            add_step(
                advance_line,
                "LOOP_ITERATION",
                f"End of loop body at line {advance_line}; looping back to condition at line {start_ln}.",
                variables,
                call_stack,
                nodes_at_20,
                flow_phase="LOOP_BACK",
                flow_badge=f"LOOP BACK -> L{start_ln}",
                jump_summary=f"End of loop body at Line {advance_line} -> Looping back to condition at Line {start_ln}",
            )

        add_step(
            start_ln,
            "CONDITION_FALSE",
            f"Condition `{cond_text}` evaluated to `False` at tail `Node(20)` (`{next_attr}` is `{null_tok}`).",
            variables,
            call_stack,
            nodes_at_20,
            flow_phase="CONDITION_EVAL",
            flow_badge="CONDITION CHECK",
            condition_expression=cond_text,
            condition_result="FALSE",
            jump_summary=f"Condition False -> Exiting loop to Line {end_ln}",
        )
        add_step(
            end_ln,
            "RETURN",
            f"Exited `{func_name}` leaving tail node `20` unprinted.",
            variables,
            call_stack,
            nodes_at_20,
            flow_phase="TERMINATE",
            flow_badge="PROGRAM END",
            jump_summary=f"Completed {func_name} at Line {end_ln} -> End of trace",
        )
    elif structure_report["topic_classification"] == "Recursion":
        cond_ln = structure_report["conditions"][0]["start_line"] if structure_report["conditions"] else min(func_line + 1, func_end)
        cond_expr = structure_report["conditions"][0]["expression"] if structure_report["conditions"] else "n <= 1"
        rec_ln = next(
            (ln for ln in range(func_line + 1, func_end + 1) if func_name in lines[ln - 1]),
            func_end,
        )
        for n_val in (3, 2, 1):
            stack = ["<program>"] + [f"{func_name}(n={k})" for k in range(3, n_val - 1, -1)]
            add_step(
                func_line,
                "FUNCTION_CALL",
                f"Entered `{func_name}(n={n_val})`.",
                {"n": str(n_val)},
                stack,
                [],
                flow_phase="RECURSIVE_CALL" if n_val < 3 else "FUNCTION_CALL",
                flow_badge="RECURSIVE CALL" if n_val < 3 else "FUNCTION CALL",
                jump_summary=f"Calling {func_name}(n={n_val}) at Line {func_line}",
            )
            is_base = n_val <= 1
            add_step(
                cond_ln,
                "CONDITION_TRUE" if is_base else "CONDITION_FALSE",
                f"Base-case check `{cond_expr}` is `{is_base}` for `n={n_val}`.",
                {"n": str(n_val)},
                stack,
                [],
                flow_phase="CONDITION_EVAL",
                flow_badge="CONDITION CHECK",
                condition_expression=cond_expr,
                condition_result="TRUE" if is_base else "FALSE",
                jump_summary=f"Base case {'met' if is_base else 'not met'} -> {'Returning 1' if is_base else f'Recursing at Line {rec_ln}'}",
            )
        add_step(
            func_end,
            "RETURN",
            f"Unwound recursive frames and returned `6` from `{func_name}(3)`.",
            {"result": "6"},
            ["<program>"],
            [],
            flow_phase="TERMINATE",
            flow_badge="PROGRAM END",
            jump_summary=f"Unwound call stack -> Returned 6 at Line {func_end}",
        )
    elif loops:
        loop = loops[0]
        start_ln = loop["start_line"]
        end_ln = loop["end_line"]
        cond_text = lines[start_ln - 1].strip() if 1 <= start_ln <= len(lines) else "loop"
        call_stack = ["<program>", f"{func_name}(sample)"]
        add_step(
            func_line,
            "FUNCTION_CALL",
            f"Invoked `{func_name}` on sample data.",
            {"input": "[10, 20, 30]"},
            call_stack,
            [],
            flow_phase="FUNCTION_CALL",
            flow_badge="FUNCTION CALL",
            jump_summary=f"Entering {func_name} at Line {func_line} -> Line {start_ln}",
        )
        running_total = 0
        for idx, val in enumerate((10, 20, 30)):
            running_total += val
            add_step(
                start_ln,
                "LOOP_ITERATION",
                f"Loop iteration {idx + 1}: accumulated `{val}` (`total = {running_total}`).",
                {"i": str(idx), "total": str(running_total)},
                call_stack,
                [],
                flow_phase="CONDITION_EVAL",
                flow_badge="LOOP CHECK",
                condition_expression=cond_text,
                condition_result="TRUE",
                jump_summary=f"Iteration {idx + 1} at Line {start_ln} -> Body executes",
            )
            loop_env = {"i": idx, "total": running_total, "sum": running_total}
            for body_ln in range(start_ln + 1, end_ln):
                printed = _extract_multilang_print_output(lines[body_ln - 1], loop_env)
                if printed is not None:
                    stdout_chunks.append(printed)
                    add_step(
                        body_ln,
                        "CONSOLE_OUTPUT",
                        f"Printed `{printed.rstrip()}` on iteration {idx + 1}.",
                        {k: str(v) for k, v in loop_env.items()},
                        call_stack,
                        [],
                        flow_phase="BODY_EXECUTE",
                        flow_badge="CONSOLE OUTPUT",
                        jump_summary=f"Console output at Line {body_ln}",
                    )
            add_step(
                max(start_ln, end_ln - 1),
                "LOOP_ITERATION",
                f"Completed iteration {idx + 1}; looping back to line {start_ln}.",
                {"i": str(idx), "total": str(running_total)},
                call_stack,
                [],
                flow_phase="LOOP_BACK",
                flow_badge=f"LOOP BACK -> L{start_ln}",
                jump_summary=f"End of body -> Looping back to Line {start_ln}",
            )
        add_step(
            end_ln,
            "RETURN",
            f"Completed loop and returned `{running_total}`.",
            {"total": str(running_total)},
            call_stack,
            [],
            flow_phase="TERMINATE",
            flow_badge="PROGRAM END",
            jump_summary=f"Loop finished -> Returned {running_total} at Line {end_ln}",
        )
    else:
        # Sequential / general program tracer for C, C++, Java, JS, TS, Rust, Go.
        env: dict[str, Any] = {}
        str_vars: dict[str, str] = {}
        call_stack = ["<program>"]

        # 1. Preprocessor / package / import headers first.
        header_re = re.compile(r"^\s*(?:#\s*(?:include|define|pragma)\b|import\b|using\b|package\b|use\b)")
        for idx, raw_line in enumerate(lines, start=1):
            if header_re.match(raw_line):
                add_step(
                    idx,
                    "VARIABLE_ASSIGN",
                    f"Loaded directive `{raw_line.strip()}`.",
                    dict(str_vars),
                    call_stack,
                    [],
                    flow_phase="INITIALIZE",
                    flow_badge="START / INIT",
                    jump_summary=f"Processed header/import at Line {idx}",
                )

        # 2. Enter main / entry function if one exists.
        if entry_fn is not None:
            call_stack = ["<program>", f"{func_name}()"]
            add_step(
                func_line,
                "FUNCTION_CALL",
                f"Entered `{func_name}()` execution frame.",
                dict(str_vars),
                call_stack,
                [],
                flow_phase="FUNCTION_CALL",
                flow_badge="FUNCTION CALL",
                jump_summary=f"Starting `{func_name}()` at Line {func_line}",
            )
            scan_start = func_line + 1
            scan_end = func_end
        else:
            scan_start = 1
            scan_end = len(lines)

        assign_re = re.compile(
            r"^\s*(?:const\s+|let(?:\s+mut)?\s+|var\s+|auto\s+|int\s+|long\s+|float\s+|double\s+|char\s*\*?\s*|bool\s+|string\s+|String\s+|size_t\s+)?([A-Za-z_]\w*)\s*(?::=|=)\s*(.+?)\s*;?\s*$"
        )
        if_re = re.compile(r"^\s*(?:else\s+)?if\s*\((.+)\)\s*\{?\s*$|^\s*(?:else\s+)?if\s+(.+?)\s*\{\s*$")
        ret_re = re.compile(r"^\s*return(?:\s+(.*?))?\s*;?\s*$")

        skip_until_brace_depth: int | None = None
        brace_depth = 0
        ln = scan_start
        while ln <= scan_end and len(steps) < MAX_SIMULATION_STEPS - 1:
            raw_line = lines[ln - 1]
            stripped = raw_line.strip()

            if skip_until_brace_depth is not None:
                brace_depth += raw_line.count("{") - raw_line.count("}")
                if brace_depth <= skip_until_brace_depth:
                    skip_until_brace_depth = None
                ln += 1
                continue

            brace_depth += raw_line.count("{") - raw_line.count("}")

            if (
                not stripped
                or stripped in {"{", "}", "};"}
                or stripped.startswith(("//", "/*", "*", "#"))
                or header_re.match(raw_line)
            ):
                ln += 1
                continue

            # Check print/output statements before generic assignment regex.
            printed = _extract_multilang_print_output(stripped, env)
            if printed is not None:
                stdout_chunks.append(printed)
                preview = printed.replace("\n", "\\n")
                add_step(
                    ln,
                    "CONSOLE_OUTPUT",
                    f"Printed `{preview}` to stdout.",
                    dict(str_vars),
                    call_stack,
                    [],
                    flow_phase="BODY_EXECUTE",
                    flow_badge="CONSOLE OUTPUT",
                    jump_summary=f"Output `{preview}` at Line {ln}",
                )
                ln += 1
                continue

            ret_match = ret_re.match(stripped)
            if ret_match:
                ret_expr = (ret_match.group(1) or "").strip()
                ret_val = _eval_simple_multilang_expr(ret_expr, env) if ret_expr else None
                ret_str = "void" if ret_val is None else str(ret_val)
                add_step(
                    ln,
                    "RETURN",
                    f"Returned `{ret_str}` from `{func_name}()`.",
                    dict(str_vars),
                    call_stack,
                    [],
                    flow_phase="RETURN",
                    flow_badge="RETURN VALUE",
                    jump_summary=f"Returning `{ret_str}` at Line {ln}",
                )
                break

            if_match = if_re.match(stripped)
            if if_match:
                cond_expr = (if_match.group(1) or if_match.group(2) or "").strip()
                cond_val = _eval_simple_multilang_condition(cond_expr, env)
                taken = True if cond_val is None else cond_val
                add_step(
                    ln,
                    "CONDITION_TRUE" if taken else "CONDITION_FALSE",
                    f"Condition `{cond_expr}` evaluated to `{taken}`.",
                    dict(str_vars),
                    call_stack,
                    [],
                    flow_phase="CONDITION_EVAL",
                    flow_badge="CONDITION CHECK",
                    condition_expression=cond_expr,
                    condition_result="TRUE" if taken else "FALSE",
                    jump_summary=(
                        f"Condition `{cond_expr}` is True -> Entering branch at Line {ln + 1}"
                        if taken
                        else f"Condition `{cond_expr}` is False -> Skipping branch"
                    ),
                )
                if not taken and "{" in raw_line:
                    skip_until_brace_depth = brace_depth - 1
                ln += 1
                continue

            assign_match = assign_re.match(stripped)
            if assign_match and not stripped.startswith(("if", "else", "for", "while", "switch", "return")):
                var_name = assign_match.group(1)
                rhs_expr = assign_match.group(2)
                val = _eval_simple_multilang_expr(rhs_expr, env)
                env[var_name] = val
                str_vars[var_name] = repr(val) if isinstance(val, str) else str(val)
                add_step(
                    ln,
                    "VARIABLE_ASSIGN",
                    f"Set `{var_name} = {str_vars[var_name]}`.",
                    dict(str_vars),
                    call_stack,
                    [],
                    flow_phase="INITIALIZE" if len(steps) <= 2 else "BODY_EXECUTE",
                    flow_badge="VARIABLE ASSIGN",
                    jump_summary=f"Assigned {var_name} = {str_vars[var_name]} at Line {ln}",
                )
            ln += 1

        if steps:
            add_step(
                steps[-1]["line_number"],
                "RETURN",
                "Program execution completed cleanly.",
                dict(str_vars),
                ["<program>"],
                [],
                flow_phase="TERMINATE",
                flow_badge="PROGRAM END",
                jump_summary="Program finished -> End of trace",
            )

    _finalize_next_lines(steps)
    return {
        "status": "ok",
        "language": language,
        "final_output": "".join(stdout_chunks),
        "total_steps": len(steps),
        "truncated": len(steps) >= MAX_SIMULATION_STEPS,
        "steps": steps,
        "code_structure_report": structure_report,
    }


def simulate_code_execution(
    source_code: str,
    language: str = "python",
) -> dict[str, Any]:
    """Run a deterministic, bounded AST/CST step-by-step simulation with zero code execution."""
    lang = language.strip().lower()
    analysis = analyze_source_code(source_code, language=lang)
    if analysis["status"] != "ok" or analysis["tree"] is None:
        return {
            "status": "error",
            "language": lang,
            "message": analysis["message"],
            "line": analysis["line"],
            "final_output": "",
            "total_steps": 0,
            "truncated": False,
            "steps": [],
            "code_structure_report": None,
        }

    if lang != "python":
        return _simulate_multilang_cst(source_code, lang)

    tree: ast.Module = analysis["tree"]
    structure_report = _extract_python_structure_report(tree, analysis["lines"])
    simulator = _PythonAstSimulator()
    try:
        simulator.run(tree)
    except ValueError as exc:
        _finalize_next_lines(simulator.steps)
        return {
            "status": "error",
            "language": "python",
            "message": str(exc),
            "line": None,
            "final_output": "".join(simulator.stdout_chunks),
            "total_steps": len(simulator.steps),
            "truncated": simulator.truncated,
            "steps": simulator.steps,
            "code_structure_report": structure_report,
        }

    _finalize_next_lines(simulator.steps)
    return {
        "status": "ok",
        "language": "python",
        "final_output": "".join(simulator.stdout_chunks),
        "total_steps": len(simulator.steps),
        "truncated": simulator.truncated,
        "steps": simulator.steps,
        "code_structure_report": structure_report,
    }
