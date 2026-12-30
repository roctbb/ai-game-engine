"""Bounded Python inspection for tutor inputs and outputs. No execution or imports."""

import ast
import re
import textwrap
from dataclasses import dataclass

from arena_tutor.rules import Guide


@dataclass(frozen=True)
class Finding:
    reason: str
    line: int
    message: str
    given: int | None = None


def _fragment(source: str) -> str:
    """An answer may replace just a branch or its header, leaving the pupil's body intact."""
    code = textwrap.dedent(source).strip("\n")
    first = code.lstrip()
    if re.match(r"^(?:elif\b|else\s*:)", first):
        code = "if False: pass\n" + code
    elif re.match(r"^(?:except\b|finally\s*:)", first):
        code = "try: pass\n" + code
    lines = code.splitlines()
    if lines and re.search(r":\s*(?:#.*)?$", lines[-1]):
        code += "\n" + re.match(r"\s*", lines[-1]).group() + "    pass"
    return code


def _name(node, name):
    return isinstance(node, ast.Name) and node.id == name


def _key(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _index(node):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and type(node.operand.value) is int
    ):
        return -node.operand.value
    return None


def _access_issue(node, profile, role, rebound):
    if not isinstance(node, ast.Subscript) or not isinstance(node.ctx, ast.Load):
        return None
    base = node.value
    grid = profile.grid
    if grid and grid.name not in rebound:
        axis = None
        if _name(base, grid.name):
            axis = 0
        elif isinstance(base, ast.Subscript) and _name(base.value, grid.name):
            axis = 1
        index = _index(node.slice)
        if axis is not None and index is not None:
            size = grid.shape[axis]
            if not -size <= index < size:
                return Finding(
                    "bounds",
                    node.lineno,
                    (
                        f"В измерении {axis + 1} массива {grid.name} индекс {index} выходит за границы. "
                        f"При отсчёте от нуля допустимы индексы от 0 до {size - 1}."
                    ),
                )
    if profile.state_name in rebound or not (profile.state_keys or profile.role_keys):
        return None
    key = _key(node.slice)
    if _name(base, profile.state_name) and key is not None:
        allowed = set(profile.state_keys)
        if role in profile.role_keys:
            allowed.update(profile.role_keys[role])
        else:
            for keys in profile.role_keys.values():
                allowed.update(keys)
        if key not in allowed:
            return Finding(
                "state_key",
                node.lineno,
                f"Этого ключа нет на верхнем уровне {profile.state_name} для этой роли.",
            )
    return None


def inspect_python(source: str, guide: Guide, role: str | None, *, snippet: bool) -> Finding | None:
    """Report one definite problem. Unfinished participant files remain valid questions."""
    if snippet and (len(source) > 1600 or len(source.splitlines()) > 20):
        return Finding("length", 1, "Для примера нужно выделить более короткий фрагмент.")
    if not snippet and (not source or len(source) > 16000):
        return None
    text = _fragment(source) if snippet else source
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        return Finding("syntax", exc.lineno or 1, "Проверь синтаксис и отступы Python.")
    except (ValueError, RecursionError, OverflowError):
        return Finding("syntax", 1, "Не удалось разобрать выражение Python.")
    if not tree.body and snippet:
        return Finding("empty", 1, "В примере нет выполняемых строк.")
    if snippet:
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name in guide.entrypoints
            ):
                return Finding("entrypoint", node.lineno, "Главную функцию бота собираешь ты.")
    try:
        return next(iter(findings(tree, guide, role)), None)
    except RecursionError:
        return Finding("syntax", 1, "Слишком сложное выражение для проверки Python.")


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.Lambda, ast.ClassDef)


def _scopes(root):
    """Keep local assignments in one helper from disabling checks in another."""
    pending = [root]
    while pending:
        scope = pending.pop()
        nodes = []
        todo = [scope]
        while todo:
            node = todo.pop()
            nodes.append(node)
            if node is not scope and isinstance(node, _SCOPES):
                pending.append(node)
            else:
                todo.extend(ast.iter_child_nodes(node))
        yield scope, nodes


def _call_issue(node, functions, profile):
    if not isinstance(node.func, ast.Name) or node.func.id not in functions:
        return None
    function = functions[node.func.id]
    if (
        function.decorator_list
        or node.keywords
        or any(isinstance(a, ast.Starred) for a in node.args)
    ):
        return None
    spec = function.args
    names = [arg.arg for arg in spec.posonlyargs + spec.args]
    if len(node.args) < len(names) - len(spec.defaults) or (
        len(node.args) > len(names) and not spec.vararg
    ):
        return Finding(
            "arity", node.lineno, f"Проверь число аргументов при вызове {function.name}.",
            given=len(node.args),
        )
    # Swapping two ordinary values can be intentional (e.g. comparing coordinates).
    # Only flag an exact transposition of the game's distinct input objects.
    if profile.grid:
        grid, state = profile.grid.name, profile.state_name
        passed = dict(zip(names, node.args))
        if _name(passed.get(grid), state) and _name(passed.get(state), grid):
            return Finding(
                "arguments",
                node.lineno,
                f"В вызове {function.name} перепутаны аргументы {grid} и {state}.",
            )
    return None


def _scope_issues(scope, nodes, guide, role, functions):
    profile = guide.profile
    rebound = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    # A student can add keys to a personal dictionary. Do not treat it as the original input.
    for node in nodes:
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
        ):
            rebound.add(node.value.id)
    params = set()
    if isinstance(scope, _FUNCTIONS):
        params = {a.arg for a in scope.args.posonlyargs + scope.args.args + scope.args.kwonlyargs}
    helpers = {
        **functions,
        **{n.name: n for n in nodes if n is not scope and isinstance(n, _FUNCTIONS)},
    }
    for node in nodes:
        if isinstance(node, (ast.For, ast.AsyncFor)) and params:
            for target in ast.walk(node.target):
                if not isinstance(target, ast.Name) or target.id not in params:
                    continue
                # A comprehension does not leak its iteration variable in Python 3.
                if any(
                    isinstance(n, ast.Name)
                    and isinstance(n.ctx, ast.Load)
                    and n.id == target.id
                    and n.lineno > node.end_lineno
                    for n in nodes
                ):
                    yield Finding(
                        "shadow",
                        node.lineno,
                        f"Цикл перезаписывает параметр {target.id}, который читается после цикла. "
                        "Возьми другое имя для переменной цикла.",
                    )
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id not in rebound
            and node.func.id not in params
            and (issue := _call_issue(node, helpers, profile))
        ):
            yield issue
        if profile.imports is not None and isinstance(node, (ast.Import, ast.ImportFrom)):
            names = (
                [node.module] if isinstance(node, ast.ImportFrom) else [i.name for i in node.names]
            )
            if getattr(node, "level", 0) or any(name not in profile.imports for name in names):
                yield Finding("module", node.lineno, "Этот импорт недоступен в Python данной игры.")
        if failure := _access_issue(node, profile, role, rebound):
            yield failure
        if profile.state_name in rebound or not profile.map_keys:
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr != "get" or not node.args:
                continue
            mapping, key = node.func.value, _key(node.args[0])
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            mapping, key = node.value, _key(node.slice)
        else:
            continue
        if isinstance(mapping, ast.Subscript) and _name(mapping.value, profile.state_name):
            allowed = profile.map_keys.get(_key(mapping.slice))
            if allowed and key is not None and key not in allowed:
                yield Finding(
                    "map_key", node.lineno, "Такой метки в этом словаре входных данных нет."
                )


def findings(tree: ast.Module, guide: Guide, role: str | None) -> list[Finding]:
    functions = {n.name: n for n in tree.body if isinstance(n, _FUNCTIONS)}
    issues = [
        issue
        for scope, nodes in _scopes(tree)
        for issue in _scope_issues(scope, nodes, guide, role, functions)
    ]
    return sorted(issues, key=lambda x: (x.line, x.reason, x.message))
