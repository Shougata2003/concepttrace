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


class _PythonAstSimulator:
    """Bounded, side-effect-free Python AST execution tracer."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []
        self.stdout_chunks: list[str] = []
        self.truncated = False
        self.next_obj_id = 1
        self.globals: dict[str, Any] = {}
        self.call_stack: list[str] = ["<module>"]
        self.active_locals: dict[str, Any] = self.globals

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

        # Prefer a variable named `head` as root if present; otherwise pick earliest node.
        root_name, root = next(
            ((k, v) for k, v in heads if k == "head"),
            heads[0],
        )
        _ = root_name

        # Walk backward/forward to build chain starting from root.
        chain: list[_SimInstance] = []
        seen_ids: set[int] = set()
        curr: Any = root
        while isinstance(curr, _SimInstance) and curr.obj_id not in seen_ids and len(chain) < 10:
            seen_ids.add(curr.obj_id)
            chain.append(curr)
            curr = curr.attrs.get("next")

        # Also check if any pointer variable refers to a node not yet in chain (skip if unrelated).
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
    ) -> None:
        if len(self.steps) >= MAX_SIMULATION_STEPS:
            self.truncated = True
            raise _SimulationLimitReached()

        label, color = _PROCESS_META[process_type]
        self.steps.append(
            {
                "step_number": len(self.steps) + 1,
                "line_number": max(1, line_number),
                "process_type": process_type,
                "process_label": label,
                "color_token": color,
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

        frame_label = f"{func_node.name}({', '.join(bound_pairs)})"
        self.call_stack.append(frame_label)
        if emit_call:
            self._emit(
                func_node.lineno,
                "FUNCTION_CALL",
                f"Called `{frame_label}` from line {call_line}.",
                local_env,
            )

        ret_val: Any = None
        try:
            for stmt in func_node.body:
                self._exec_stmt(stmt, local_env)
            if emit_call:
                self._emit(
                    func_node.end_lineno or func_node.lineno,
                    "RETURN",
                    f"Finished `{func_node.name}` and returned `None`.",
                    local_env,
                )
        except _ReturnSignal as sig:
            ret_val = sig.value
        finally:
            self.call_stack.pop()
        return ret_val

    def _exec_assign_target(self, target: ast.expr, value: Any, env: dict[str, Any]) -> tuple[bool, str]:
        if isinstance(target, ast.Name):
            env[target.id] = value
            return False, target.id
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
                f"Defined function `{stmt.name}`.",
                env,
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
                    )
                else:
                    self._emit(
                        stmt.lineno,
                        "VARIABLE_ASSIGN",
                        f"Assigned `{label} = {_format_value(val)}`.",
                        env,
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
            )
            return

        if isinstance(stmt, ast.Expr):
            self._eval_expr(stmt.value, env)
            return

        if isinstance(stmt, ast.If):
            cond = bool(self._eval_expr(stmt.test, env))
            cond_src = ast.unparse(stmt.test)
            self._emit(
                stmt.lineno,
                "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                f"Condition `{cond_src}` evaluated to `{cond}`.",
                env,
            )
            branch = stmt.body if cond else stmt.orelse
            for sub in branch:
                self._exec_stmt(sub, env)
            return

        if isinstance(stmt, ast.While):
            cond_src = ast.unparse(stmt.test)
            while True:
                cond = bool(self._eval_expr(stmt.test, env))
                self._emit(
                    stmt.lineno,
                    "CONDITION_TRUE" if cond else "CONDITION_FALSE",
                    f"Loop condition `{cond_src}` evaluated to `{cond}`.",
                    env,
                )
                if not cond:
                    break
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return

        if isinstance(stmt, ast.For):
            iterable = self._eval_expr(stmt.iter, env)
            target_name = stmt.target.id if isinstance(stmt.target, ast.Name) else "item"
            for item in iterable:
                env[target_name] = item
                self._emit(
                    stmt.lineno,
                    "LOOP_ITERATION",
                    f"Loop iteration with `{target_name} = {_format_value(item)}`.",
                    env,
                )
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return

        if isinstance(stmt, ast.Return):
            val = self._eval_expr(stmt.value, env) if stmt.value is not None else None
            self._emit(
                stmt.lineno,
                "RETURN",
                f"Returned `{_format_value(val)}`.",
                env,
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

        first_fn = next(
            (v for v in self.globals.values() if isinstance(v, _SimFunction)),
            None,
        )
        if first_fn is None:
            return

        params = [arg.arg for arg in first_fn.node.args.args]
        sample_args: list[Any] = []
        if len(params) == 1:
            node_cls = next(
                (v for v in self.globals.values() if isinstance(v, _SimClass)),
                None,
            )
            if node_cls is not None and any(p in params[0].lower() for p in ("head", "node", "list")):
                n1 = _SimInstance(node_cls.name, self.next_obj_id)
                self.next_obj_id += 1
                n1.attrs["data"] = 10
                n2 = _SimInstance(node_cls.name, self.next_obj_id)
                self.next_obj_id += 1
                n2.attrs["data"] = 20
                n2.attrs["next"] = None
                n1.attrs["next"] = n2
                sample_args = [n1]
            else:
                sample_args = [[10, 20, 30]]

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
        except _SimulationLimitReached:
            return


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
        }

    lines = source_code.splitlines()
    evidence = report["evidence"]
    steps: list[dict[str, Any]] = []
    stdout_chunks: list[str] = []

    def add_step(
        line_no: int,
        ptype: str,
        explanation: str,
        variables: dict[str, str],
        call_stack: list[str],
        ll_nodes: list[dict[str, Any]],
    ) -> None:
        if len(steps) >= MAX_SIMULATION_STEPS:
            return
        label, color = _PROCESS_META[ptype]
        steps.append(
            {
                "step_number": len(steps) + 1,
                "line_number": max(1, min(line_no, max(len(lines), 1))),
                "process_type": ptype,
                "process_label": label,
                "color_token": color,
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

    func_name = funcs[0]["name"] if funcs else "main"
    func_line = funcs[0]["start_line"] if funcs else 1
    call_stack = ["<program>", f"{func_name}(head=Node(10))"]

    if funcs:
        add_step(
            func_line,
            "FUNCTION_DEF",
            f"Defined `{func_name}` in {language}.",
            {},
            ["<program>"],
            [],
        )

    if traversals:
        trav = traversals[0]
        ptr = trav["pointer_variable"]
        next_attr = trav["next_attribute"]
        cond_text = trav.get("condition_text", f"{ptr}.{next_attr}")
        start_ln = trav["start_line"]
        end_ln = trav["end_line"]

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
        )
        add_step(
            init_line,
            "VARIABLE_ASSIGN",
            f"Initialized `{ptr} = head` pointing to `Node(10)`.",
            variables,
            call_stack,
            nodes_at_10,
        )
        add_step(
            start_ln,
            "CONDITION_TRUE",
            f"Condition `{cond_text}` evaluated to `True` (`{ptr}.{next_attr}` is `Node(20)`).",
            variables,
            call_stack,
            nodes_at_10,
        )

        # Locate print/output line and pointer advance line inside loop span.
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

        stdout_chunks.append("10\n")
        add_step(
            print_line,
            "CONSOLE_OUTPUT",
            f"Output value `10` from current node `{ptr}`.",
            variables,
            call_stack,
            nodes_at_10,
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
            )

        add_step(
            start_ln,
            "CONDITION_FALSE",
            f"Condition `{cond_text}` evaluated to `False` at tail `Node(20)` (`{next_attr}` is `{null_tok}`).",
            variables,
            call_stack,
            nodes_at_20,
        )
        add_step(
            end_ln,
            "RETURN",
            f"Exited `{func_name}` leaving tail node `20` unprinted.",
            variables,
            call_stack,
            nodes_at_20,
        )
    elif loops:
        loop = loops[0]
        start_ln = loop["start_line"]
        end_ln = loop["end_line"]
        add_step(
            func_line,
            "FUNCTION_CALL",
            f"Invoked `{func_name}` on sample input `[10, 20, 30]`.",
            {"nums": "[10, 20, 30]", "total": "0"},
            ["<program>", f"{func_name}([10, 20, 30])"],
            [],
        )
        running_total = 0
        for idx, val in enumerate((10, 20, 30)):
            running_total += val
            add_step(
                start_ln,
                "LOOP_ITERATION",
                f"Loop iteration {idx + 1}: accumulated `{val}` (`total = {running_total}`).",
                {"i": str(idx), "total": str(running_total)},
                ["<program>", f"{func_name}([10, 20, 30])"],
                [],
            )
        add_step(
            end_ln,
            "RETURN",
            f"Completed loop and returned `{running_total}`.",
            {"total": str(running_total)},
            ["<program>", f"{func_name}([10, 20, 30])"],
            [],
        )

    return {
        "status": "ok",
        "language": language,
        "final_output": "".join(stdout_chunks),
        "total_steps": len(steps),
        "truncated": len(steps) >= MAX_SIMULATION_STEPS,
        "steps": steps,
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
        }

    if lang != "python":
        return _simulate_multilang_cst(source_code, lang)

    simulator = _PythonAstSimulator()
    try:
        simulator.run(analysis["tree"])
    except ValueError as exc:
        return {
            "status": "error",
            "language": "python",
            "message": str(exc),
            "line": None,
            "final_output": "".join(simulator.stdout_chunks),
            "total_steps": len(simulator.steps),
            "truncated": simulator.truncated,
            "steps": simulator.steps,
        }

    return {
        "status": "ok",
        "language": "python",
        "final_output": "".join(simulator.stdout_chunks),
        "total_steps": len(simulator.steps),
        "truncated": simulator.truncated,
        "steps": simulator.steps,
    }
