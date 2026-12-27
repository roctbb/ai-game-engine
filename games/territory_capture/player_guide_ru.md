# 🟩 Захват территории

Замыкайте контуры и захватывайте землю. У каждой из двух, трёх или четырёх команд в начале квадрат **3 × 3** на общем поле 30 × 30.

## 🎮 Правила и ход игры

![Ход 29. У каждой команды по 35 клеток. Яркие линии за игроками ещё не приносят очков. Пока игрок не вернётся на свою землю, линию можно перерезать.](renderer/guide/match.webp)

За пределами своих владений вы оставляете след. Вернитесь на свою землю, чтобы получить след и все клетки, отрезанные контуром от внешних границ поля. Внутри может оказаться и чужая земля.

### ✂️ Когда опасно возвращаться

1. Игроки ходят одновременно. При споре за клетку или попытке поменяться местами участники останутся на месте. Выйти за край нельзя.
2. Движок проверяет шаги по следам начала хода. Наступили на чужой след — выбывает его хозяин, на свой — вы сами. Ожидание на конце следа безопасно. Два игрока могут уничтожить друг друга.
3. Выжившие замыкают контуры по одной исходной карте. Если на клетку претендует несколько команд, она сохраняет прежнего владельца. Закраска сама по себе не перерезает след и не убивает стоящего там соперника.
4. Команда без единой клетки выбывает. Её земля освобождается, след исчезает.

### 🏆 Как выиграть

Последняя команда побеждает досрочно. Через **240 ходов** сравнивают площадь. Один квадрат из 5 × 5 клеток стоит 25 очков вместе с границей. При равной наибольшей площади или одновременном выбывании всех оставшихся будет ничья.

## 🤖 Структура бота

Напишите `make_move(state)`. Верните одну строку. Неизвестная команда означает ожидание.

| Шаг | Ответ бота | Новая клетка |
| --- | --- | --- |
| Вверх | `"up"` | `(x, y - 1)` |
| Вправо | `"right"` | `(x + 1, y)` |
| Вниз | `"down"` | `(x, y + 1)` |
| Влево | `"left"` | `(x - 1, y)` |
| Подождать | `"stay"` | `(x, y)` |

### 📋 Что хранится в state

| Поле | Смысл |
| --- | --- |
| `me`, `active_slots` | Ваш цвет и список цветов в матче |
| `tick`, `turns_left`, `max_turns` | Сколько ходов прошло, сколько осталось и лимит |
| `width`, `height` | Размеры поля |
| `territory[x][y]` | Цвет владельца или `None` |
| `players[color]` | Координаты `x`, `y`, признак участия `alive`, незаконченный след `trail` |
| `areas[color]` | Площадь владений |

### 🧭 Где заканчивается ваша земля

`x` растёт вправо от нуля, `y` — вниз. Буквы `R`, `B`, `G` и `Y` обозначают красных, синих, зелёных и жёлтых, точка — нейтральную землю. Нажмите на `(5, 8)`. Здесь уже есть красный след, но сама клетка ещё не принадлежит красным. След хранится отдельно, списком пар `[x, y]`.

```grid (5, 8)
..............................
..............................
..RRR....................GGG..
..RRRRRRR.............GGGGGG..
..RRRRRRR.............GGGGGG..
...RRRRRR.............GGGGG...
...RRRRRR.............GGGGG...
...RRRRRR.............GGGGG...
......................GGGGG...
..............................
..............................
..............................
..............................
..............................
..............................
..............................
..............................
..............................
..............................
..............................
..............................
...YYYYY......................
...YYYYY.............BBBBBB...
...YYYYY.............BBBBBB...
...YYYYY.............BBBBBB...
..YYYYYY.............BBBBBBB..
..YYYYYY.............BBBBBBB..
..YYY....................BBB..
..............................
..............................

R state["territory"][{x}][{y}] == state["me"]
. state["territory"][{x}][{y}] is None
```

## 🎯 Как вернуться к своим

Пока след пуст, бот идёт к середине. Выйдя наружу, ищет кратчайший путь домой в обход своего следа. Это способ потренировать возврат. Для большого захвата нужно подольше идти снаружи.

```python
def make_move(state):
    me = state["me"]
    player = state["players"][me]
    x, y = player["x"], player["y"]
    trail = {tuple(p) for p in player["trail"]}
    board = state["territory"]
    if not trail:
        return "right" if x < 15 else "left"
    queue = [(x, y, "")]
    seen = {(x, y)}
    for cx, cy, first in queue:
        for action, dx, dy in (("down", 0, 1), ("up", 0, -1),
                               ("left", -1, 0), ("right", 1, 0)):
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < 30 and 0 <= ny < 30):
                continue
            if (nx, ny) in trail or (nx, ny) in seen:
                continue
            if board[nx][ny] == me:
                return first or action
            seen.add((nx, ny))
            queue.append((nx, ny, first or action))
    return "stay"
```

## 🚀 Запуск и поиск ошибок

1. В лобби нажмите «Мой код». Вставьте функцию в слот `player`. Код для чтения файла нужен только для проверки на компьютере.
2. В тренировочном лобби нажмите «В очередь». Когда соберутся соперники, начнётся матч. Изменения после начала игры попадут в следующий матч.
3. Откройте повтор и найдите первый ход, где бот поступил иначе, чем вы ожидали. В редакторе справка доступна через «Условие» → «API».

### 🧪 Что проверить в повторе

В повторе остановитесь перед замыканием и сравните `areas` на двух соседних ходах. Если бот выбыл, проверьте, не пошёл ли он обратно по собственному следу. Шаг на предыдущую клетку следа смертелен.

**Пример в исходниках игры** — `examples/rectangles.py`.

## 💡 Советы

Перед выходом постройте несколько прямоугольников. В Арене функция `capture_area(territory, me, trail)` возвращает список присоединяемых клеток для полного предполагаемого следа, не меняя карту. Сравните выигрыш с числом ходов до возвращения. Если соперник доберётся до следа раньше, сократите путь.

## 📦 Пример хода в JSON

Это аргументы бота перед следующим ходом. Скачайте их кнопкой «Скачать JSON» и сохраните файл `example.json` рядом с программой.

```json
{
  "state": {
    "kind": "territory_capture",
    "active_slots": ["red","blue","green","yellow"],
    "territory": [
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,"red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow",null,null],
      [null,null,"red","red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow","yellow","yellow","yellow","yellow",null,null],
      [null,null,"red","red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow","yellow","yellow","yellow","yellow",null,null],
      [null,null,null,"red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow","yellow","yellow","yellow",null,null,null],
      [null,null,null,"red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow","yellow","yellow","yellow",null,null,null],
      [null,null,null,"red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,"yellow","yellow","yellow","yellow","yellow","yellow",null,null,null],
      [null,null,null,"red","red","red","red","red",null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue",null,null,null],
      [null,null,null,"green","green","green","green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue",null,null,null],
      [null,null,null,"green","green","green","green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue",null,null,null],
      [null,null,null,"green","green","green","green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue",null,null,null],
      [null,null,"green","green","green","green","green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue","blue",null,null],
      [null,null,"green","green","green","green","green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue","blue","blue","blue",null,null],
      [null,null,"green","green","green",null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,"blue","blue","blue",null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null],
      [null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null,null]
    ],
    "players": {
      "red": {"x": 5,"y": 8,"alive": true,"trail": [[8,8],[7,8],[6,8],[5,8]]},
      "blue": {"x": 24,"y": 21,"alive": true,"trail": [[21,21],[22,21],[23,21],[24,21]]},
      "green": {"x": 21,"y": 5,"alive": true,"trail": [[21,8],[21,7],[21,6],[21,5]]},
      "yellow": {"x": 8,"y": 24,"alive": true,"trail": [[8,21],[8,22],[8,23],[8,24]]}
    },
    "width": 30,
    "height": 30,
    "max_turns": 240,
    "turns_left": 211,
    "areas": {"red": 35,"blue": 35,"green": 35,"yellow": 35},
    "tick": 29,
    "me": "red"
  }
}
```

### 💻 Как проверить один ход на компьютере

Поставьте этот код после функции из раздела «Как вернуться к своим». В Арене `make_move` вызывается автоматически, там проверочный код не нужен.

```python
import json

with open("example.json", encoding="utf-8") as file:
    turn = json.load(file)

print(make_move(turn["state"]))
```

Ожидаемый ответ — `up`.
