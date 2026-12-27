from arena_tutor.retrieval import select_chapters
from arena_tutor.rules import Guide, guide_for


def select(guide, question, **context):
    return select_chapters(guide, dict(question=question, slot="p1", **context))


def test_topic_switch_and_followup_only_use_current_dialogue():
    guide = Guide("API", {"Маяк": "Свет зажигают ночью.", "Плот": "Держится на воде."})
    prior = dict(question="Где находится маяк?", same_chat=True, slot="p1")
    followup = "А если там двое?"
    assert list(select(guide, followup, history=[prior])) == ["Маяк"]
    assert list(select(guide, "А плот?", history=[prior])) == ["Плот"]
    for change in (
        dict(same_chat=False),
        dict(slot="p2"),
        dict(kind="reset"),
        dict(character="other"),
    ):
        assert not select(guide, followup, history=[prior | change])


def test_code_uses_selected_access_and_ignores_comments_logs_and_errors():
    guide = Guide("API", {"Заряд": "power_left", "Дальность": "max_range", "Туман": "fog"})
    code = "x = data['max_range']\ny = data['power_left'] # data['fog']\nprint('fog')"
    for turn in [
        {"focus_lines": [2, 2]},
        {"error": {"line": 2, "message": "fog"}, "logs": ["max_range"]},
    ]:
        assert list(select(guide, "Почему ошибка?", code=code, turn=turn)) == ["Заряд"]
    assert list(select(guide, "Ошибка", code=code + "\nif (")) == ["Заряд", "Дальность"]
    assert not select(guide, "О чём пишут газеты?", code=code)


def test_update_reindexes_content_and_uses_overview_for_broad_rules():
    guide = Guide("API", {"Старт": "Колокол", "Финиш": "Шлагбаум"})
    assert list(select(guide, "Где колокол?")) == ["Старт"]
    guide.chapters.update({"Старт": "Начало", "Финиш": "Колокол"})
    assert select(guide, "Где колокол?") == {"Финиш": "Колокол"}
    assert select(guide, "Какие правила?", intent="rules") == {"Старт": "Начало"}


def test_whole_chapter_limits_and_deterministic_ties():
    for length, count in [(4500, 1), (2500, 3), (200, 3)]:
        chapters = {str(n): "Радар" + "!" * (length - 5) for n in range(10)}
        assert select(Guide("API", chapters), "Радар") == dict(list(chapters.items())[:count])


def test_scoreboard_and_multiple_sources_stay_available():
    sleigh = guide_for("sleigh_chase_v1")
    rules = select(sleigh, "За удержание подарка дают очки?")
    assert any("удержание" in body and "11 очков" in body for body in rules.values())
    forest = guide_for("enchanted_forest_v1")
    assert "Подарки и очки" in select(forest, "У двух команд одновременно звезда. Кто выиграл?")
    assert "Порядок хода" in select(forest, "Сугроб растает сам? Через сколько?")
    knight = guide_for("knight_coins_v1")
    selected = select(knight, "Сдвиг коня. Может ли он перепрыгнуть стену и приземлиться в яму?")
    assert "Цель" in selected and "Конь собирает монеты" in selected


def test_programming_answers_get_each_games_documented_python_limits():
    for slug in ("coins_right_down_v1", "maze_escape_v1", "sleigh_chase_v1", "enchanted_forest_v1"):
        guide = guide_for(slug)
        for intent in ("chat", "idea", "debug"):
            selected = select(guide, "Как обойти поле?", intent=intent)
            limits = selected["Ограничения Python"]
            assert "collections.deque" in limits
            assert "Что можно улучшить" not in limits
            if slug in ("coins_right_down_v1", "maze_escape_v1"):
                assert "нельзя импортировать" in limits
                assert "Общий формат карты" in selected
            else:
                assert "Можно импортировать" in limits
            assert len(selected) <= 3 and sum(map(len, selected.values())) <= 7500


def test_runtime_subsection_does_not_expose_its_parent_or_sibling_lesson():
    from arena_tutor.rules import _chapters

    text = (
        "## Подсказки\nДо раздела\n### Ограничения Python\nДоступны списки.\n"
        "### Следующий шаг\nПосле раздела\n## Цель\nВыйти на финиш."
    )
    assert _chapters(text) == {"Ограничения Python": "Доступны списки.", "Цель": "Выйти на финиш."}


def test_live_debug_controls_and_distinct_time_limits_reach_the_tutor():
    for slug in ("sleigh_chase_v1", "enchanted_forest_v1"):
        guide = guide_for(slug)
        for question in ("Как увидеть, что видит персонаж?", "Какой лимит времени?"):
            text = select(guide, question, intent="chat")["Ограничения Python"]
            assert "Несколько ходов" in text and "`state`" in text and "`print`" in text
            assert "1 секунда процессорного времени" in text
            assert "Время работы всего матча" in text
