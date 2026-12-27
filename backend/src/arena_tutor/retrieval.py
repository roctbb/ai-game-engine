"""Rank whole public guide chapters locally, preserving citation titles and text."""

import math
import re
import tokenize
from collections import Counter
from functools import lru_cache
from io import StringIO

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


def select_chapters(guide: Guide, payload: dict) -> dict[str, str]:
    chapters = guide.chapters
    if len(chapters) <= 1:
        return chapters.copy()
    entries, weights = _index(tuple(chapters.items()))
    question = payload["question"]
    turn = payload.get("turn") or {}
    # Generated error questions quote the exercise title, not the cause of the error.
    if turn.get("source") == "local_check" and turn.get("error"):
        question = question.replace(turn["title"], "")
    query = _terms(question)
    if turn.get("source") == "local_check" and not turn.get("error"):
        query |= _terms(turn["title"] + " " + turn["prompt"])
    boosts = dict.fromkeys(query, 1.0)
    if (
        not turn.get("error")
        and re.search(
            r"^(а |и |тогда|почему[? ]*$|что дальше|поясни|подробнее)|\b(там|тогда|это|их|ему|ней)\b",
            question,
            re.I,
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
    # Allow supporting sections in compact guides where a rule spans short chapters.
    threshold = 0.32 if sum(map(len, chapters.values())) < 1500 else 0.65
    for title, score in ranked:
        if len(selected) == _MAX_CHAPTERS or score < ranked[0][1] * threshold:
            break
        if len(chapters[title]) <= remaining:
            selected[title] = chapters[title]
            remaining -= len(chapters[title])
    if not selected and (
        payload.get("intent") in {"reference", "rules"} or (not query and not turn.get("error"))
    ):
        # A broad request for rules needs a citable overview.
        first = next(iter(chapters))
        selected[first] = chapters[first]
    return selected
