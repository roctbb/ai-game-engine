from arena_tutor.profile import Profile, Topic
from arena_tutor.retrieval import select_chapters, select_evidence
from arena_tutor.rules import PYTHON_LIMITS, Guide, guide_for


def select(guide, question, **context):
    return select_chapters(guide, dict(question=question, slot="p1", **context))


def test_qualified_sources_beat_earlier_broad_topics_and_redundant_chapters():
    guide = Guide(
        "API",
        {"А": "Свет", "Б": "Свет", "В": "Кнопка", "Г": "Свет и кнопка", "Д": "Батарея"},
        Profile(
            topics=(
                Topic(words=("свет",), chapters=("А",), checks=("общее",)),
                Topic(words=("свет",), also=("кнопк*",), chapters=("Б", "В"), checks=("точное",)),
            )
        ),
    )
    chapters, checks = select_evidence(guide, {"question": "Свет и кнопка"})
    assert list(chapters) == ["Б", "В"]
    assert checks == ("точное",)
    assert list(select(guide, "Свет, кнопка, батарея")) == ["Б", "В", "Д"]
    chapters, checks = select_evidence(guide, {"question": "Свет"})
    assert next(iter(chapters)) == "А" and checks == ("общее",)


def test_missing_or_oversized_bundle_skips_its_checks_and_uses_next_matching_topic():
    profile = Profile(
        topics=(
            Topic(words=("камень",), also=("вес",), chapters=("А", "Б"), checks=("неполное",)),
            Topic(words=("камень",), chapters=("В",), checks=("полное",)),
        )
    )
    for extra in ({}, {"Б": "б" * 4000}):
        chapters = {"А": "а" * 4000, "В": "в", **extra}
        result, checks = select_evidence(
            Guide("API", chapters, profile), {"question": "Вес, камень"}
        )
        assert result == {"В": "в"}
        assert checks == ("полное",)


def test_review_pins_runtime_and_role_before_fitting_the_topic():
    guide = Guide(
        "API",
        {PYTHON_LIMITS: "ограничения", "А": "роль", "Б": "б", "В": "в", "Г": "г"},
        Profile(
            topics=(
                Topic(words=("маяк",), also=("свет",), chapters=("Б", "В"), checks=("два",)),
                Topic(words=("маяк",), chapters=("Г",), checks=("один",)),
            )
        ),
        role_titles={"scout": "А"},
    )
    turn = {
        "source": "local_check",
        "title": "Маяк",
        "prompt": "Свет",
        "move": {"end": [1, 0]},
        "review": True,
    }
    result, checks = select_evidence(
        guide, {"question": "другие проверки", "intent": "chat", "character": "scout", "turn": turn}
    )
    assert list(result) == [PYTHON_LIMITS, "А", "Г"]
    assert checks == ("один",)


def test_direct_topic_wins_over_history_but_a_followup_can_still_use_it():
    guide = Guide(
        "API",
        {"А": "а", "Б": "б"},
        Profile(
            topics=(
                Topic(words=("фонарь",), also=("батарея",), chapters=("А",), checks=("старое",)),
                Topic(words=("маяк",), chapters=("Б",), checks=("новое",)),
            )
        ),
    )
    prior = {"question": "Фонарь, батарея?", "same_chat": True, "slot": "p1"}
    assert select(guide, "А маяк?", history=[prior]) == {"Б": "б"}
    assert select(guide, "А там двое?", history=[prior]) == {"А": "а"}
    assert not select(guide, "А там двое?", history=[prior | {"same_chat": False}])


def test_game_packages_select_evidence_for_quantities_coordinates_and_commands():
    forest = guide_for("enchanted_forest_v1")
    timer = select(forest, "Где посмотреть, сколько сугробу осталось?", intent="rules")
    assert "drift_turns" in timer["Словарь state"] and ".get((8, 5), 0)" in timer["Эльф"]
    gifts = select(forest, "Как узнать, сколько подарков в рюкзаке?", intent="rules")
    assert "gifts" in gifts["Словарь state"] and "capacity" in gifts["Словарь state"]
    assert "Запас базы" in gifts["Подарки и очки"]
    assert PYTHON_LIMITS not in gifts
    steal = select(forest, "Сколько можно украсть из запасов базы?", intent="chat")
    assert "затем происходят кражи" in steal["Подарки и очки"]
    assert "**Олень** `D` | 2" in steal["Первый матч"]
    bridge = select(guide_for("blinking_bridge_v1"), "Как узнать, доступен ли мост?", intent="chat")
    assert "-2" in bridge["Что получает программа"]
    sleigh = guide_for("sleigh_chase_v1")
    assert "build_left" in select(sleigh, "Хочу построить стену слева")["Снеговик"]
    keep = select(sleigh, "Снеговик держит расстояние от эльфа", intent="chat")
    assert "has_gift" in keep["Шпаргалка по карте"]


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


def test_short_followup_finds_a_unique_literal_action_when_no_rule_was_selected():
    guide = Guide(
        "API",
        {PYTHON_LIMITS: "Python", "Свет": "Включить фонарь — `light`.", "Вода": "Команда `sail`."},
        entrypoints=("play",),
    )
    previous = {"same_chat": True, "slot": "p1", "question": "а сейчас?", "draft_relation": "changed"}
    code = "def helper(): return 'sail'\ndef play():\n    # return 'sail'\n    return 'light'"

    def chapters(program=code, prior=previous, **turn):
        return list(select(
            guide, "а сейчас?", intent="chat", code=program,
            turn={"source": "draft", **turn}, history=[prior],
        ))

    assert chapters() == [PYTHON_LIMITS, "Свет"]
    assert chapters(prior={**previous, "question": "Вода"}) == [PYTHON_LIMITS, "Вода"]
    assert chapters(prior={**previous, "slot": "p2"}) == [PYTHON_LIMITS]
    assert chapters(inspection={"line": 1}) == [PYTHON_LIMITS]
    assert chapters(last_check={"title": "Проверка"}) == [PYTHON_LIMITS]
    assert chapters(code.replace("'light'", "'light' + suffix")) == [PYTHON_LIMITS]
    assert chapters(code.replace("# return", "if ok: return")) == [PYTHON_LIMITS]
    assert chapters("def play():\n    def helper(): return 'light'") == [PYTHON_LIMITS]
    assert chapters("def play():") == [PYTHON_LIMITS]
    guide.chapters["Ещё"] = "Другая команда `light`."
    assert chapters() == [PYTHON_LIMITS]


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


def test_chat_keeps_game_rules_alongside_pinned_python_limits():
    sleigh = guide_for("sleigh_chase_v1")
    forest = guide_for("enchanted_forest_v1")
    question = "Потерял подарок, подобрал со снега и донёс. Сколько очков?"
    assert "Первый матч" in select(sleigh, question, intent="chat")
    question = "Можно ли обменяться местами за один ход?"
    assert "Поле и движение" in select(sleigh, question, intent="chat")
    assert "Порядок хода" in select(forest, question, intent="chat")
    rules = select(forest, "Сколько снежков может нести эльф?", intent="chat")
    assert "трёх снежков" in rules["Эльф"]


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
