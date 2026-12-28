"""Static checks on a single virtual replacement. Never run or persist the merged file."""

import ast
import builtins
import dis
from types import CodeType

from arena_tutor.inspection import Finding, findings
from arena_tutor.rules import Guide


def _names(module: CodeType, guide: Guide):
    """Use Python's own scope resolution, including nested functions and comprehensions."""
    known = set(vars(builtins)) | set(guide.profile.globals)
    for op in dis.get_instructions(module):
        if op.opname == "STORE_NAME":
            known.add(op.argval)
        if op.opname == "IMPORT_STAR":
            # Cannot enumerate the exports without importing the module.
            return
    pending = [module]
    while pending:
        block = pending.pop()
        pending.extend(c for c in block.co_consts if isinstance(c, CodeType))
        assigned = set()
        for op in dis.get_instructions(block):
            if op.opname == "STORE_FAST":
                assigned.add(op.argval)
            if op.opname == "LOAD_FAST_CHECK" and op.argval not in assigned:
                yield Finding(
                    "unbound",
                    op.positions.lineno or block.co_firstlineno,
                    f"Локальное имя {op.argval} читается до присваивания.",
                )
            reads_global = op.opname == "LOAD_GLOBAL" or (
                block is module and op.opname == "LOAD_NAME"
            )
            if reads_global and op.argval not in known:
                yield Finding(
                    "undefined",
                    op.positions.lineno or block.co_firstlineno,
                    f"В этой области видимости не определено имя {op.argval}.",
                )


def _analyse(source: str, guide: Guide, role: str | None):
    tree = ast.parse(source)
    # ast.parse on its own accepts e.g. 'return' outside a function. Never eval/exec.
    module = compile(tree, "<draft>", "exec", dont_inherit=True)
    return tree, [*findings(tree, guide, role), *_names(module, guide)]


def _entries(tree: ast.Module, guide: Guide):
    return [
        (node.name, ast.dump(node.args))
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in guide.entrypoints
    ]


def inspect_draft(source: str, guide: Guide, role: str | None) -> Finding | None:
    if not source or len(source) > 16000:
        return None
    try:
        _, issues = _analyse(source, guide, role)
        return min(issues, key=lambda x: x.line, default=None)
    except SyntaxError as exc:
        return Finding("syntax", exc.lineno or 1, "Проверь синтаксис и отступы Python.")
    except (ValueError, RecursionError, OverflowError):
        return Finding("syntax", 1, "Не удалось разобрать выражение Python.")


def inspect_edit(guide: Guide, payload: dict, snippet: str, edit: dict) -> Finding | None:
    """Ranges are inclusive, 1-based. end == start - 1 inserts before start."""
    source = payload.get("code") or ""
    lines = source.replace("\r\n", "\n").split("\n")
    start, end = edit.get("start"), edit.get("end")
    if (
        not source
        or len(source) > 16000
        or payload.get("mode") != "learn"
        or payload.get("intent") not in {"chat", "idea"}
        or (payload.get("turn") or {}).get("action") == "explain"
        or type(start) is not int
        or type(end) is not int
        or not 1 <= start <= end + 1 <= len(lines) + 1
        or end - start >= 20
    ):
        return Finding("range", 1, "Не удалось определить место исправления.")
    replacement = snippet.replace("\r\n", "\n").split("\n")
    merged = "\n".join([*lines[: start - 1], *replacement, *lines[end:]])
    if len(merged) > 16000 or merged == "\n".join(lines):
        return Finding("change", start, "Нужна небольшая правка, которая меняет черновик.")
    role = payload.get("character")
    try:
        try:
            original, old = _analyse(source, guide, role)
        except SyntaxError:
            # Fixes of syntax and indentation errors are especially useful.
            original, old = None, []
        tree, issues = _analyse(merged, guide, role)
        if original and _entries(original, guide) != _entries(tree, guide):
            return Finding("entrypoint", start, "Правка меняет главную функцию бота.")
        # An unrelated issue elsewhere in the pupil's file must not hide a new fix.
        shift = len(replacement) - (end - start + 1)
        unchanged = {
            (i.line if i.line < start else i.line + shift, i.reason, i.message)
            for i in old
            if i.line < start or i.line > end
        }
        for issue in sorted(issues, key=lambda x: x.line):
            if (issue.line, issue.reason, issue.message) not in unchanged:
                return issue
    except SyntaxError as exc:
        return Finding(
            "syntax", exc.lineno or start, "После вставки нарушен синтаксис или отступы Python."
        )
    except (ValueError, RecursionError, OverflowError):
        return Finding("syntax", start, "Не удалось проверить программу после вставки.")
    return None
