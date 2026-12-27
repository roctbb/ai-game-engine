"""Build the tutor's sources from the same public documentation as the game page."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

from app.dependencies import get_games_root
from game_catalog.infrastructure.manifest_loader import find_game_manifest_path, load_game_manifest
from shared.kernel import InvariantViolationError


@dataclass(frozen=True)
class Guide:
    api: str
    chapters: dict[str, str]


PYTHON_LIMITS = "Ограничения Python"


# Omit teaching material even when it shares a page with the rules.
_TEACHING = re.compile(
    r"🎯|подсказк|совет|стратег|тактик|алгоритм|решени|пример|упражнен|разбор|"
    r"быстрый старт|первый матч|что попробовать первым|запуск|как думать|как решать|важная идея|проверьте координаты|"
    r"^\W*(?:поиск|как найти|как перебрать|как посмотреть на|как проверить|как устроена функция)",
    re.I,
)
_LESSON_START = re.compile(
    r"^(?:\S+\s+){0,3}(?:стратегия|идея|идеи|план|пример|решение|подсказка)\b.*:\s*$", re.I
)
_COACHING = re.compile(
    r"\b(?:def|import|return|lambda|BFS|DFS)\b|стратег|тактик|алгоритм|подсказк|"
    r"\bлучше |выгоднее|перебер[её]м|запустите такого|попробуйте заменить|выбирайте кратчайший",
    re.I,
)


def _paragraphs(text: str) -> Iterator[tuple[str, str]]:
    # Remove fenced blocks before interpreting headings, including headings in code.
    text = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", "", text)
    text = re.sub(r"<!--\s*hint\b.*?(?=^##? |\Z)", "", text, flags=re.M | re.S | re.I)
    text = re.sub(r"<!--.*?-->|!\[[^\n]*?\]\([^)]*\)", "", text, flags=re.S)
    title = "Правила"
    skip_level = 0
    runtime_section = False
    for raw in text.splitlines():
        line = raw.strip()
        heading = re.match(r"^(#{1,6})\s+(.+)", line)
        if heading:
            level, label = len(heading[1]), heading[2].strip()
            # Runtime constraints may be a subsection of a teaching page.
            runtime_section = label == PYTHON_LIMITS
            if runtime_section:
                continue
            if skip_level and level > skip_level:
                continue
            skip_level = level if _TEACHING.search(label) else 0
            # The first-match page starts with setup steps, then has separate
            # subsections for game rules such as scoring and hero abilities.
            if level == 2 and label == "Первый матч":
                skip_level = 3
            if level <= 2:
                title = re.sub(r"^\W+\s*", "", label) or "Правила"
                continue
        if skip_level and not runtime_section:
            continue
        if _LESSON_START.search(line.strip("* ")):
            skip_level = 2
            continue
        if raw.startswith(("    ", "\t")) or "renderer/" in line:
            continue
        if _COACHING.search(line):
            # Keep factual sentences that share a paragraph with a hint.
            line = " ".join(
                sentence for sentence in re.split(r"(?<=[.!?])\s+", line)
                if not _COACHING.search(sentence)
            )
        yield (PYTHON_LIMITS if runtime_section else title), line


@lru_cache(maxsize=64)
def _chapters(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    for title, line in _paragraphs(text):
        sections.setdefault(title, []).append(line)
    chapters = {}
    # Fit the GeekClass request contract. Keep whole lines and cite each part separately.
    budget = 32000
    for title, lines in sections.items():
        name = "Описание API" if title == "API" else title
        part = 1
        for line in lines:
            if len(line) > 5000:
                continue
            if name in chapters and len(chapters[name]) + len(line) + 1 > 5000:
                part += 1
                name = f"{title} · {part}"
            if not line and (not chapters.get(name) or chapters[name].endswith("\n")):
                continue
            if len(line) + 1 > budget or (name not in chapters and len(chapters) >= 24):
                break
            chapters[name] = (chapters[name] + "\n" if name in chapters else "") + line
            budget -= len(line) + 1
    return {name: body.strip() for name, body in chapters.items() if body.strip()}


def guide_for(slug: str) -> Guide | None:
    try:
        path = find_game_manifest_path(games_root=get_games_root(), game_id=slug)
        manifest = load_game_manifest(path)
        doc = path.parent / "docs/player_guide_ru.md"
        if not doc.is_file():
            doc = path.parent / "player_guide_ru.md"
        chapters = _chapters(doc.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, InvariantViolationError):
        return None
    if not chapters:
        return None
    # player_instruction is the public API description served by /games/{id}/docs.
    return Guide((manifest.player_instruction or "").strip() or manifest.title, chapters.copy())
