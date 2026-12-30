import pytest

from arena_tutor.harness import plan_chat, prepare_request
from arena_tutor.rules import Guide, guide_for


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("сделай краткий пересказ кода из правил", "rules"),
        ("Как ходит олень?", "rules"),
        ("Может ли мой герой идти вверх?", "rules"),
        ("Что написано в правилах?", "rules"),
        ("Где вкладка «Мой персонаж»?", "rules"),
        ("Как основным сделать другого героя?", "rules"),
        ("Можно ли шагнуть через угол?", "rules"),
        ("Сколько будет очков?", "rules"),
        ("напиши поиск в ширину", "chat"),
        ("напиши код", "chat"),
        ("Напиши пример на 10 строк", "chat"),
        ("Ну напиши в чат", "chat"),
        ("Покажи код!", "chat"),
        ("Напиши проверку соседней клетки", "chat"),
        ("Напиши в чат отдельную функцию для пути домой", "chat"),
        ("Что означает KeyError?", "chat"),
        ("Как называется переменная с количеством предметов?", "chat"),
        ("Помоги мне написать путь к подарку по лесу", "chat"),
        ("Как работает BFS?", "chat"),
        ("Напиши функцию по этим правилам", "chat"),
        ("Почему мой бот стоит?", "draft"),
        ("Почему герой застрял?", "draft"),
        ("Посмотри, что у меня не так", "draft"),
        ("Так код рабочий или нет?", "draft"),
        ("Я про функцию collect, она работает или нет?", "draft"),
        ("Добавь это в функцию collect", "draft"),
        ("Что у меня на 3-й строке?", "draft"),
        ("Объясни мой код по правилам", "draft"),
        ("А что в последней проверке?", "draft"),
        ("Ошибка в строке 10", "draft"),
        ("Исправь мой код", "draft"),
        ("Почему у меня KeyError?", "draft"),
        ("Как это понять?", "chat"),
    ],
)
def test_learning_routes_are_independent_of_game_and_tab(prompt, expected):
    for guide in (Guide(api="", chapters={}), guide_for("enchanted_forest_v1")):
        assert plan_chat(guide, prompt, "p1", "deer", []) == expected


def test_implicit_context_requires_same_slot_and_character_and_stops_at_reset():
    guide = Guide(api="", chapters={})
    last = dict(slot="p1", character="pilot", kind="hint", input_source="local_check")

    def follow(rows):
        return plan_chat(guide, "А почему?", "p1", "pilot", rows)

    assert follow([last]) == "draft"
    assert plan_chat(guide, "А сейчас?", "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, "Не понимаю, объясни проще", "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, "Скажи, что надо добавить", "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, "Скажи, что надо добавить", "p1", "pilot", []) == "chat"
    use_it = "Как дойти до цели с помощью этой функции?"
    assert plan_chat(guide, use_it, "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, use_it, "p1", "pilot", [last | {"input_source": "question"}]) == "chat"
    assert plan_chat(guide, use_it, "p1", "other", [last]) == "chat"
    assert plan_chat(guide, "Что она возвращает?", "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, "Как её вызвать?", "p1", "pilot", [last]) == "draft"
    assert plan_chat(guide, "Сколько у него очков?", "p1", "pilot", [last]) == "rules"
    assert plan_chat(guide, "Напиши в чат", "p1", "pilot", [last]) == "chat"
    assert plan_chat(guide, "Напиши функцию кратчайшего пути", "p1", "pilot", [last]) == "chat"
    assert follow([last | {"kind": "rules", "input_source": "reference"}]) == "rules"
    for change in ({"slot": "p2"}, {"character": "other"}, {"kind": "reset"}, {"kind": "off_topic"}):
        assert follow([last, last | change]) == "chat"
    assert plan_chat(guide, "Сколько ходов?", "p1", "pilot", [last]) == "rules"
    assert plan_chat(guide, "Напиши код", "p1", "pilot", [last | {"kind": "rules"}]) == "chat"


def test_short_code_follow_up_uses_a_single_missing_predicate_not_a_game_name():
    guide = Guide(api="API", chapters={"Карта": "Клетки карты."})
    last = dict(
        kind="snippet", same_chat=True, slot="p1", character="pilot", question="Напиши обход карты",
        example="def search(start, allowed):\n    if start and allowed(start, (x, y)):\n        return 1",
    )
    data = dict(
        question="Напиши код!", mode="learn", intent="chat", slot="p1", character="pilot",
        code=None, turn=None, history=[last],
    )
    task = prepare_request(guide, data)
    follow = task["turn"]["follow_up"]
    assert follow["provided"] == "search"
    assert follow["missing_predicate"] == "allowed"
    assert follow["called_as"] == "allowed(start, (x, y))"
    assert data["turn"] is None and data["question"] == task["question"]
    for changes in (
        {"question": "Напиши код сортировки"}, {"character": "other"}, {"slot": "p2"}, {"code": "x = 0"},
        {"mode": "debug"}, {"intent": "rules"}, {"intent": "reference"},
        {"turn": {"source": "snapshot"}}, {"turn": {"source": "draft", "focus_lines": [1, 2]}},
    ):
        assert "follow_up" not in (prepare_request(guide, data | changes)["turn"] or {})
    for changes in (
        {"same_chat": False}, {"kind": "hint"}, {"example": "def f(:"},
        {"example": "def f(x):\n    if check(x): return x"},
        {"example": "def f(a, b):\n    if a(x) and b(x): return 1"},
        {"example": "def f(a):\n    if a('not an identifier'): return 1"},
        {"example": "def f(a):\n    if a(do_something()): return 1"},
        {"example": "def f(a):\n    def inner(a):\n        if a(x): return 1"},
    ):
        assert not prepare_request(guide, data | {"history": [last | changes]})["turn"]


def test_path_reuses_only_an_adjacent_pair_of_related_helpers():
    guide = Guide(api="API", chapters={"Карта": "Клетки карты."})
    row = dict(kind="snippet", same_chat=True, slot="p1", character=None)
    search = row | dict(
        example="def search(start, allowed):\n    if not allowed(start, goal): return None"
    )
    check = row | dict(example="def allowed(a, b):\n    return a != b")

    def follow(rows, prompt="Помоги написать путь к цели"):
        data = dict(
            question=prompt, mode="learn", intent="chat", slot="p1", character=None,
            code=None, turn=None, history=rows,
        )
        return (prepare_request(guide, data)["turn"] or {}).get("follow_up")

    assert follow([search, check])["called_as"] == "allowed(start, goal)"
    factory = check | dict(example="def build():\n    def allowed(a, b): return a != b\n    return allowed")
    assert follow([search, factory])["provided"] == ["search", "build"]
    assert not follow([search, check], "Объясни путь без кода")
    assert not follow([search, check], "Напиши сортировку")
    assert not follow([check])
    assert not follow([search, check | {"example": "def unrelated(a): return a"}])
    for boundary in ({"same_chat": False}, {"character": "other"}, {"slot": "p2"}, {"kind": "reset"}):
        assert not follow([search | boundary, check])
        assert not follow([search, check | boundary])


def test_forest_role_and_home_questions_have_current_public_sources():
    guide = guide_for("enchanted_forest_v1")

    def request(prompt):
        intent = plan_chat(guide, prompt, "p1", "elf", [])
        return prepare_request(guide, dict(question=prompt, intent=intent, mode="learn", character="elf"))

    for prompt in ("Как основным сделать Эльфа?", "Где вкладка «Мой персонаж»?"):
        result = request(prompt)
        assert result["intent"] == "rules"
        article = result["chapters"]["Турнир"]
        for label in ("Код", "Роль", "Опубликовать в запас", "Сделать основной"):
            assert f"«{label}»" in article
        assert "Мой персонаж" not in article
    result = request("Напиши функцию кратчайшего пути для возвращения домой")
    assert result["intent"] == "chat"
    assert {"Карта", "Подарки и очки"} <= result["chapters"].keys()
    assert 'state["bases"]' in result["chapters"]["Подарки и очки"]
    assert "Сдавать подарки" in result["chapters"]["Подарки и очки"]
    assert sum(map(len, result["chapters"].values())) <= 7500
    assert any("bases" in check for check in result["turn"]["rule_checks"])
    home = request("А теперь как домой пойти с помощью этой функции?")
    assert "Подарки и очки" in home["chapters"]
    gifts = request("Как называется переменная с количеством подарков в инвентаре?")
    assert "gifts" in gifts["chapters"]["Словарь state"]


def test_short_reference_recovers_the_same_examples_chapters_without_sharing_a_new_file():
    guide = guide_for("enchanted_forest_v1")
    previous = dict(
        slot="p1", character="elf", kind="snippet", question="Как пойти домой с помощью этой функции?",
        input_source="question", same_chat=True,
    )
    prompt = "Что он возвращает и как его использовать?"
    for source, route in (("local_check", "draft"), ("draft", "draft"), ("question", "chat")):
        history = [previous | {"input_source": source}]
        assert plan_chat(guide, prompt, "p1", "elf", history) == route
    data = dict(
        mode="learn", intent="chat", question=prompt, slot="p1", character="elf",
        turn=None, code=None, history=[previous],
    )
    result = prepare_request(guide, data)
    assert "Подарки и очки" in result["chapters"]
    assert result["code"] is None
    for changes in ({"character": "other"}, {"slot": "p2"}, {"same_chat": False}, {"kind": "reset"}):
        other = prepare_request(guide, data | {"history": [previous | changes]})
        assert "Подарки и очки" not in other["chapters"]
