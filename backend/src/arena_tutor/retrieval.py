"""Rank whole public guide chapters locally, preserving citation titles and text."""

import ast
import math
import re
import tokenize
from collections import Counter
from functools import lru_cache
from io import StringIO

from arena_tutor.profile import Topic
from arena_tutor.routing import refers_to_code, wants_code_example
from arena_tutor.rules import PYTHON_LIMITS, Guide

_MAX_CHAPTERS = 3
_MAX_CHARS = 7500
_STOP = set(
    """
как что где когда чем кто это эти если или уже еще мне его для про там тут почему какое
какой какая какие какую сколько мой мои нас вас при все меня есть будет после можно
может могут чтобы этом том тот так значит делать хочу очень теперь игре игра игры
правила расскажи объясни помоги найти причину проверка ошибки ошибка строке произошло даже следующий следующем только через надо
нужно свой сразу одним один одну два двух одновременно место месте вообще они нее него зачем
готовую напиши часто других первый прямо тоже куда каждый ход ходу ходов хода сам
""".split()
)


def _terms(text: str) -> set[str]:
    terms = set()
    for word in re.findall(r"[а-я]{3,}|[a-z_]\w*", text.lower().replace("ё", "е")):
        if word in _STOP:
            continue
        # "Обменяться местами" and "поменяться местами" describe the same move.
        # Preserve the plural so it doesn't match every mention of a place.
        if word in {"обменяться", "поменяться", "местами"}:
            terms.add("местами" if word == "местами" else "поменяться")
            continue
        if word.startswith(("подобра", "подбер")):
            word = "подбор"
        elif word.startswith(("потеря", "потерю", "потере")):
            word = "потеря"
        elif word in {"несет", "несут", "несешь", "несем", "несете"}:
            word = "нести"
        # Match Russian inflections, but keep API identifiers and map symbols intact.
        if "а" <= word[0] <= "я":
            # Let prefixed verb forms match the same action (двигаются, сдвигаются).
            if word.endswith(("ется", "ются", "утся", "ится", "атся", "ятся")):
                word = re.sub(r"^(?:про|под|пере|при|с|вы|за)(?=.{8})", "", word)
            word = re.sub(
                r"(?<=...)(?:ами|ями|ого|ему|ому|ыми|ими|ах|ях|ов|ев|ей|ом|ем|ам|ям|ая|ое|ую|ый|ий|ые|ие|[аеиоуыюяь])$",
                "",
                word,
            )
        terms.add(word)
    return terms


@lru_cache(maxsize=64)
def _index(chapters: tuple[tuple[str, str], ...]):
    entries = []
    frequency = Counter()
    for title, body in chapters:
        heading = _terms(title)
        lines = [_terms(line) for line in body.splitlines() if line]
        words = Counter(word for line in lines for word in line)
        words.update({word: 4 for word in heading})
        frequency.update(words.keys())
        entries.append((title, heading, lines, words))
    weights = {word: 0.35 + math.log(len(entries) / count) for word, count in frequency.items()}
    return entries, weights


def _accesses(code: str, turn: dict) -> set[str]:
    """Only subscript names and literal keys, never comment or error text."""
    first, last = turn.get("focus_lines") or (1, 16001)
    line = (turn.get("error") or {}).get("line")
    if line:
        first = last = line
    terms = set()
    previous = None
    try:
        for token in tokenize.generate_tokens(StringIO(code).readline):
            if previous and first <= token.start[0] <= last:
                if token.string == "[" and previous.type == tokenize.NAME:
                    terms.add(previous.string.lower())
                if previous.string == "[" and token.type == tokenize.STRING:
                    key = token.string[1:-1]
                    if key.isidentifier():
                        terms.add(key.lower())
            previous = token
    except (tokenize.TokenError, SyntaxError):
        pass  # An unfinished draft can still have useful identifiers.
    return terms


def _action_chapter(guide: Guide, code: str) -> str | None:
    """A fixed return value can identify a rule after a short follow-up."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None
    actions = set()
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name not in guide.entrypoints:
            continue
        for node in ast.walk(fn):
            if node is not fn and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                return None  # Do not mistake a nested helper's result for a command.
            if not isinstance(node, ast.Return):
                continue
            value = node.value.value if isinstance(node.value, ast.Constant) else None
            if not isinstance(value, str) or not value.isidentifier():
                return None
            actions.add(value)
    if len(actions) != 1:
        return None
    literal = f"`{actions.pop()}`"
    matches = [title for title, body in guide.chapters.items() if literal in body]
    return matches[0] if len(matches) == 1 else None


def _topic(
    guide: Guide, question: str, selected: dict[str, str], remaining: int,
) -> Topic | None:
    """Prefer a qualified topic. Only pin sets we can actually send together."""
    if not guide.profile.topics:
        return None
    words = set(re.findall(r"\w+", question.lower().replace("ё", "е")))

    def matches(patterns: tuple[str, ...]) -> bool:
        for pattern in patterns:
            term = pattern.lower().replace("ё", "е")
            if term.endswith("*"):
                if any(word.startswith(term[:-1]) for word in words):
                    return True
            elif term in words:
                return True
        return False

    for topic in sorted(guide.profile.topics, key=lambda rule: not rule.also):
        if not matches(topic.words) or (topic.also and not matches(topic.also)):
            continue
        needed = set(topic.chapters) - selected.keys()
        if not needed <= guide.chapters.keys() or len(needed) + len(selected) > _MAX_CHAPTERS:
            continue
        if sum(len(guide.chapters[k]) for k in needed) <= remaining:
            return topic
    return None


def select_chapters(guide: Guide, payload: dict) -> dict[str, str]:
    return select_evidence(guide, payload)[0]


def select_evidence(guide: Guide, payload: dict) -> tuple[dict[str, str], tuple[str, ...]]:
    chapters = guide.chapters
    if len(chapters) <= 1:
        topic = _topic(guide, payload["question"], {}, _MAX_CHARS)
        return chapters.copy(), topic.checks if topic else ()
    entries, weights = _index(tuple(chapters.items()))
    question = payload["question"]
    turn = payload.get("turn") or {}
    # A full check lists unrelated exercises and their commands. Rank the attached
    # frame, not the other nine tests or the prose of an automatic request.
    if turn.get("source") == "local_check" and turn.get("review"):
        question = ""
    # Generated error questions quote the exercise title, not the cause of the error.
    if turn.get("source") == "local_check" and turn.get("error"):
        question = question.replace(turn["title"], "")
    query = _terms(question)
    topic = question
    if turn.get("source") == "local_check" and not turn.get("error"):
        topic += " " + turn["title"] + " " + turn["prompt"]
        query |= _terms(turn["title"] + " " + turn["prompt"])
    boosts = dict.fromkeys(query, 1.0)
    followup = ""
    if (
        not turn.get("error")
        and (
            wants_code_example(question)
            or refers_to_code(question)
            or re.search(
                r"^(а |и |тогда|почему[? ]*$|что дальше|поясни|подробнее)|\b(там|тогда|это|их|ему|ней)\b",
                question,
                re.I,
            )
        )
        and len(query & weights.keys()) < 3
        and not any(query & heading for _, heading, _, _ in entries)
    ):
        for row in reversed(payload.get("history", [])):
            if not row.get("same_chat"):
                continue
            if row.get("kind") != "reset" and all(
                row.get(key, payload.get(key)) == payload.get(key) for key in ("slot", "character")
            ):
                for term in _terms(row["question"]):
                    boosts.setdefault(term, 0.6)
                followup = row["question"]
            break
    if payload.get("code") and (
        turn.get("error")
        or turn.get("focus_lines")
        or turn.get("move")
        or re.search(r"код|функци|ошиб|бот|строк|почему", question, re.I)
    ):
        for term in _accesses(payload["code"], turn):
            boosts[term] = 4.0 if turn.get("error") or turn.get("focus_lines") else 1.2
    scores = {term: factor * weights[term] for term, factor in boosts.items() if term in weights}

    def overlap(words):
        return sum(scores[term] for term in sorted(scores.keys() & words))

    duration = re.search(
        r"через сколько|как долго|сколько (?:ходов|раундов|секунд)", question, re.I
    )
    ranked = []
    for title, heading, lines, words in entries:
        # Prefer evidence together in one paragraph over scattered incidental mentions.
        score = sum(
            scores[word] * math.log1p(words[word]) for word in sorted(scores.keys() & words.keys())
        )
        score += 1.5 * overlap(heading) + max(map(overlap, lines), default=0)
        if (
            duration
            and score
            and any(
                re.search(r"\d+\s+(?:ход|раунд|секунд)", line) and scores.keys() & _terms(line)
                for line in chapters[title].splitlines()
            )
        ):
            score += 1.5 * sum(scores.values())
        if score:
            ranked.append((title, score))
    ranked.sort(key=lambda item: -item[1])
    selected = {}
    remaining = _MAX_CHARS
    # A programming question need not name the unavailable library. Include
    # the public runtime contract even when it has no words in common.
    if PYTHON_LIMITS in chapters and payload.get("intent") in {"chat", "idea", "debug", "turn"}:
        selected[PYTHON_LIMITS] = chapters[PYTHON_LIMITS]
        remaining -= len(chapters[PYTHON_LIMITS])
        ranked = [(title, score) for title, score in ranked if title != PYTHON_LIMITS]
        if len(chapters) == 2 and not ranked:
            # Keep the only game description, just as before adding the limits.
            ranked = [(title, 1.0) for title in chapters if title != PYTHON_LIMITS]
    if turn.get("review") and turn.get("move"):
        role_title = guide.role_titles.get(payload.get("character"))
        if role_title in chapters and role_title not in selected and len(chapters[role_title]) <= remaining:
            selected[role_title] = chapters[role_title]
            remaining -= len(chapters[role_title])
    support = _topic(guide, topic, selected, remaining)
    if not support and followup:
        support = _topic(guide, topic + " " + followup, selected, remaining)
    if support:
        for title in support.chapters:
            if title not in selected:
                selected[title] = chapters[title]
                remaining -= len(chapters[title])
    # For a precise two-part match, don't spend the remaining budget on
    # chapters which only repeat terms already covered by the pinned sources.
    redundant = set()
    if support and support.also:
        covered = set()
        for title, _, _, words in entries:
            if title in support.chapters:
                covered.update(scores.keys() & words.keys())
        if covered:
            missing = scores.keys() - covered
            redundant = {title for title, _, _, words in entries if not missing & words.keys()}
        # A rules-only question about a specific mechanic can share generic
        # words (e.g. "player") with runtime limits. Require a runtime term.
        if not query & {"python", "питон", "импорт", "времен", "лимит", "памят"}:
            redundant.add(PYTHON_LIMITS)
    # Allow supporting sections in compact guides where a rule spans short chapters.
    threshold = 0.32 if sum(map(len, chapters.values())) < 1500 else 0.65
    for title, score in ranked:
        if len(selected) == _MAX_CHAPTERS or score < ranked[0][1] * threshold:
            break
        if title in redundant:
            continue
        if title not in selected and len(chapters[title]) <= remaining:
            selected[title] = chapters[title]
            remaining -= len(chapters[title])
    # "And now?" after a fix may have no relevant game chapter at all.
    # Never displace an explicit topic, selection or check with a code literal.
    if (
        followup and payload.get("code") and turn.get("source") == "draft"
        and not (selected.keys() - {PYTHON_LIMITS})
        and not any(turn.get(k) for k in ("inspection", "last_check", "focus_lines"))
        and (title := _action_chapter(guide, payload["code"]))
        and len(chapters[title]) <= remaining
    ):
        selected[title] = chapters[title]
    if not selected and (
        payload.get("intent") in {"reference", "rules"} or (not query and not turn.get("error"))
    ):
        # A broad request for rules needs a citable overview.
        first = next(iter(chapters))
        selected[first] = chapters[first]
    checks = support.checks if support and all(t in selected for t in support.chapters) else ()
    return selected, checks
