"""Choose evidence for a learning chat, independently of the visible lobby tab."""

import ast
import re
from textwrap import dedent
from typing import Literal

from arena_tutor.rules import Guide

Route = Literal["rules", "chat", "draft"]

# Prefer an explicit, narrow reference question over incidental mentions of code
# in a chapter. A mixed request to implement something stays in learning chat.
_DOCUMENT = re.compile(r"\b(?:из|по|в) (?:правил\w*|услови\w*|документаци\w*|справк\w*)\b")
_SUMMARY = re.compile(r"\b(?:переска\w*|опиши|объясни|разъясни|что делает|что написано)\b")
_WRITE = re.compile(
    r"\b(?:напиш\w*|написать|реализ\w*|допиш\w*|добав\w*|исправ\w*|перепиш\w*|запрограммир\w*|"
    r"сгенерир\w*|передела\w*|оптимиз\w*|как (?:это )?сделать|дай (?:пример|функци\w*|код))\b"
)
_STANDALONE = re.compile(
    r"\b(?:в чат|отдельн(?:о|ую функцию|ый пример)|без (?:моего )?(?:файла|кода|черновика)|"
    r"без (?:вставки|правок)|не меняя (?:мой )?код)\b"
)
_OWN_SOURCE = re.compile(
    r"\b(?:мой|моя|мое|мои|мою|моем|моей|моего|у меня|в этом|этот|эту) "
    r"(?:функци\w*|код\w*|файл\w*|программ\w*|решени\w*)\b"
)
_PERSONAL = re.compile(
    r"\b(?:ошиб\w*|баг\w*|исправ\w*|почини\w*|отлад\w*|проверь|чернови\w*|"
    r"(?:последн\w*|моя|мои|при|на|в|разбери|после|результат\w*) проверк\w*|"
    r"проверк\w* (?:кода|не прош\w*|упал\w*)|"
    r"строк\w* \d+|\d+(?: й| я| ю)? строк(?:а|у|е)|допиш\w*|перепиш\w*|оптимиз\w*|встав\w*|"
    r"не (?:работа\w*|идет|ходит|двига\w*|выполня\w*|запуска\w*|получа\w*)|"
    r"(?:почему|зачем) (?:мой |моя )?(?:бот|герой|программа|код|я|у меня)|"
    r"(?:стоит на месте|застря\w*|что (?:у меня )?не так|почему \w+ стоит)|"
    r"(?:работает|рабоч\w*|запустится) (?:ли|или нет)|(?:код|функция|программа) рабоч\w*|"
    r"(?:объясни|разбери|посмотри) (?:этот )?(?:код|программу)|"
    r"(?:в|про) (?:функцию|файл)|(?:разбери|посмотри) функци\w*|"
    r"[a-z]+error|traceback)\b"
)
_TECHNICAL = re.compile(
    r"\b(?:код\w*|алгоритм\w*|поиск\w*|обход\w*|путь|пути|функци\w*|программ\w*|"
    r"цикл\w*|переменн\w*|питон\w*|python|bfs|dfs|бфс|дфс|def|return|import|while|for)\b|"
    r"[\[\]()]|\w+\s*=[^=]"
)
_REFERENCE = re.compile(
    r"\b(?:правил\w*|по условию|сколько|можно ли|может ли|разрешен\w*|как ходит|"
    r"как двига\w*|как работает|как устроен\w*|как начисл\w*|что (?:делает|значит|означает)|"
    r"вкладк\w*|кнопк\w*|основн\w* (?:сдела\w*|рол\w*)|сдела\w* основн\w*|"
    r"что (?:будет|произойдет) если|кто (?:может|победит)|как выиграть по очкам)\b"
)
_CONTINUE = re.compile(
    r"^(?:а |и |тогда |почему$|подробнее|поясни|продолжи|что дальше|что это|как это|"
    r"не понимаю|не понял\w*|объясни (?:проще|понятнее)|теперь )"
)
_NEXT_EDIT = re.compile(
    r"(?:(?:скажи|покажи|а) )?что (?:(?:мне|еще|надо|нужно) )*(?:добавить|поменять|изменить)"
)
_RELATED = re.compile(
    r"\b(?:этой|эта|этого|этим|этом|такой|той же) (?:функци\w*|код\w*|проверк\w*|услови\w*|алгоритм\w*)\b"
)
_PRONOUN = re.compile(r"\b(?:он[аои]?|его|ее|им|ей|их|него|ней|них|эту|это)\b")
_OPERATION = re.compile(r"\b(?:вернет|возвраща\w*|вызыв\w*|вызва\w*|использ\w*|переда\w*|принима\w*)\b")
_CODE_AGAIN = re.compile(
    r"(?:(?:ну|а|тогда) )?(?:напиши|покажи|дай) (?:мне )?(?:(?:код|пример|функцию)(?: в чат)?|в чат)"
)
_PATH = re.compile(r"\b(?:путь|пути|маршрут\w*)\b")


def _words(prompt: str) -> str:
    return " ".join(re.findall(r"\w+|[\[\]()=]", prompt.casefold().replace("ё", "е")))


def wants_code_example(prompt: str) -> bool:
    return bool(_CODE_AGAIN.fullmatch(_words(prompt)))


def refers_to_code(prompt: str) -> bool:
    """A reference to a prior example may need its sources, even without an identifier."""
    text = _words(prompt)
    return bool(_RELATED.search(text) or (_PRONOUN.search(text) and _OPERATION.search(text)))


def _condition_calls(test: ast.expr):
    if isinstance(test, ast.BoolOp):
        for value in test.values:
            yield from _condition_calls(value)
    elif isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        yield from _condition_calls(test.operand)
    elif isinstance(test, ast.Call) and isinstance(test.func, ast.Name):
        yield test


def _helper(payload: dict, prev: dict) -> ast.FunctionDef | None:
    if not prev.get("same_chat") or prev.get("kind") != "snippet" or not prev.get("example"):
        return None
    if any(prev.get(k) != payload.get(k) for k in ("character", "slot")):
        return None
    try:
        tree = ast.parse(dedent(prev["example"]))
    except (SyntaxError, ValueError, RecursionError):
        return None
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    return functions[0] if len(functions) == 1 else None


def _predicate(fn: ast.FunctionDef) -> ast.Call | None:
    """Find one unambiguous predicate parameter without executing the snippet."""
    nested = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    if any(isinstance(n, nested) and n is not fn for n in ast.walk(fn)):
        return None
    params = {arg.arg for arg in fn.args.args}
    calls = [
        call for node in ast.walk(fn) if isinstance(node, ast.If)
        for call in _condition_calls(node.test) if call.func.id in params
    ]
    if len(calls) != 1:
        return None
    call = calls[0]
    if not call.args or call.keywords or not all(
        isinstance(node, (ast.Name, ast.Tuple, ast.Load)) for arg in call.args for node in ast.walk(arg)
    ):
        return None
    return call


def code_follow_up(payload: dict) -> dict | None:
    """Keep the interface between consecutive, approved examples in this chat."""
    history = payload.get("history")
    text = _words(payload["question"])
    short = _CODE_AGAIN.fullmatch(text)
    path = _PATH.search(text) and _WRITE.search(text)
    if not history or not (short or path):
        return None
    last = _helper(payload, history[-1])
    if not last:
        return None
    if path:
        # A previous search and its predicate can now be reused for a specific
        # destination. Do not prescribe which destination the student chooses.
        prior = _helper(payload, history[-2]) if len(history) > 1 else None
        if not prior:
            return None
        call = _predicate(prior)
        if not call or not any(
            isinstance(node, ast.FunctionDef) and node.name == call.func.id for node in ast.walk(last)
        ):
            return None
        return {
            "provided": [prior.name, last.name],
            "called_as": ast.unparse(call),
            "scope": "Путь к цели, которую передаёт участник. Если уже есть расстояния, "
            "следующий шаг — предки для восстановления пути. Сохрани проверку перехода и случай без пути.",
        }
    if not (call := _predicate(last)):
        return None
    return {
        "provided": last.name,
        "missing_predicate": call.func.id,
        "called_as": ast.unparse(call),
        "scope": "Одна недостающая проверка для предыдущей функции с теми же аргументами. "
        "Без выбора тактики и сборки бота.",
    }


def route_question(guide: Guide, prompt: str, previous: dict | None = None) -> Route:
    """Resolve an ordinary question. Explicit frames and selected lines take priority upstream."""
    text = _words(prompt)
    writing = _WRITE.search(text)
    if writing and _STANDALONE.search(text):
        return "chat"
    if _OWN_SOURCE.search(text):
        return "draft"
    if not writing and _SUMMARY.search(text) and _DOCUMENT.search(text):
        return "rules"
    if re.match(r"^(?:что такое|что значит|что означает|как избежать) (?:ошибка |ошибки )?[a-z]+error\b", text):
        return "chat"
    if _PERSONAL.search(text):
        return "draft"
    if previous and previous.get("kind") in {"reset", "off_topic"}:
        previous = None
    was_draft = previous and previous.get("input_source") in {"draft", "local_check"}
    if was_draft and (_NEXT_EDIT.fullmatch(text) or refers_to_code(prompt)):
        return "draft"
    if writing or _TECHNICAL.search(text):
        return "chat"
    if _REFERENCE.search(text) or any(_words(q) == text for q in guide.profile.faq):
        return "rules"
    if previous and _CONTINUE.search(text):
        if was_draft:
            return "draft"
        if previous.get("kind") == "rules":
            return "rules"
    # Keep all allowed answer types available if the wording is ambiguous.
    return "chat"
