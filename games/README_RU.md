# Каталог игр и задач

Этот каталог помогает быстро выбрать задачу для занятия. Во всех играх с матрицей координаты читаются как `board[x][y]`: сначала `x` по горизонтали, потом `y` по вертикали.

В каталоге **25 одиночных задач и 22 игры для нескольких участников**. Названия ведут к руководствам. [Какие игры похожи и что выбрать для занятия](../docs/GAME_CATALOG_AUDIT_RU.md).

Бот получает текущее состояние, выбирает действие, а движок обновляет мир и вызывает бота на следующем
ходу. Есть поиск пути, динамическое программирование, логические головоломки,
планирование ресурсов и действия в меняющейся среде. Все одиночные задачи видны в материалах
преподавателя. Ученики открывают их по прямой ссылке; состояний публикации и скрытия нет.

Вводные тренажёры с одноразовым вычислением ответа удалены из проекта и каталога.
В существующей БД миграция `0017_remove_intro_tasks` удаляет их записи и связанные
попытки, повторы и рабочие команды. Перед обновлением сохраняется резервная копия БД.

## Как пользоваться каталогом

1. Выбирайте задачу по механике: движение, сбор, выживание, защита или логика. Метка сложности сама по себе не определяет глубину игры.
2. `medium` - задачи, где обычно нужен BFS, DP или жадная стратегия с пересчетом цели.
3. `hard` - задачи с расширенным состоянием: время, батарейка, кислород, ключи, переключатели, движущаяся опасность, несколько змеек или логическая головоломка.
4. Для темы BFS берите лабиринты, порталы, лед, конвейеры, воду и огонь.
5. Для темы динамического программирования хорошо подходит `Монеты вправо и вниз`.
6. Для соревнований берите игры `multiplayer`: там полезно сравнивать не только свой путь, но и действия соперника.
7. Во многих играх карта меняется между запусками. Проверяйте стратегию на нескольких полях.

## 🧭 Что дать на одном занятии

| Тема | С чего начать | Что дать дальше |
| --- | --- | --- |
| Запас предметов | [Ключи и ворота](gate_keys/player_guide_ru.md) | [Переправа с досками](river_planks/player_guide_ru.md) для самостоятельной практики. Сравните цену шага с ценой доски. |
| Дозаправка | [Кислородный лабиринт](oxygen_maze/player_guide_ru.md) | На выбор [Робот-пылесос](robot_vacuum/player_guide_ru.md) или [Космический шахтер](space_miner/player_guide_ru.md). Обсудите порядок сбора. |
| Гонка за предметами | [Гонка за кристаллами](gem_race/player_guide_ru.md) | На выбор [Гонка энергии](energy_race/player_guide_ru.md) для расчёта заряда или [Монеты и ловушки](trap_coin_duel/player_guide_ru.md) для прогноза опасности. |
| Движущиеся препятствия | [Переход через дорогу](road_crossing/player_guide_ru.md) | Для короткой темы выберите одну дуэль. В [ловушках](trap_coin_duel/player_guide_ru.md) видна следующая клетка, в [«Звездах на дороге»](road_star_duel/player_guide_ru.md) её вычисляет бот. |
| Скольжение | [Ледяное поле](ice_slide/player_guide_ru.md) | [Ледяной клад](ice_treasure_duel/player_guide_ru.md) |
| Цепочки перемещений | [Побег с конвейеров](conveyor_escape/player_guide_ru.md) | [Дуэль на конвейерах](conveyor_gem_duel/player_guide_ru.md) |
| Ходы коня | [Конь собирает монеты](knight_coins/player_guide_ru.md) | [Дуэль коней](knight_duel/player_guide_ru.md) |
| Свободное пространство | [Змейка](snake/player_guide_ru.md) | [Змейка мультиплеер](multiplayer_snake/player_guide_ru.md) |
| Контроль поля | [Дуэль за территорию](territory_duel/player_guide_ru.md) | В [«Захвате территории»](territory_capture/player_guide_ru.md) добавьте борьбу за уже занятую область. |
| Оборона | [Защита базы башнями](tower_defense/player_guide_ru.md) | В [«Дуэли защитников»](defender_duel/player_guide_ru.md) решите, сколько потратить на атаку. |

В «Материалах» подсказки видны в разделе задач. При создании лобби выберите игру и посмотрите рекомендацию под её описанием. Порядок прохождения свободный.

## 🎮 Игры для нескольких участников

В столбце «Команды» указано число соперничающих сторон. В «Охотнике и беглеце» нужны программы для двух ролей, в «Танках» можно добавить поддержку. В зимних играх каждый из трёх участников пишет код для своего героя.

| Игра | Папка | Команды | Сложность | Главная идея | Примеры |
| --- | --- | --- | --- | --- | --- |
| [TanksAI Classic](tanks_ai_legacy/player_guide_ru.md) | `tanks_ai_legacy` | 2–16 | hard | Собирать монеты, выбирать между выстрелом и щитом, набирать очки за время жизни | `examples/miner_bfs.py` |
| [Аукцион кристаллов](crystal_auction/player_guide_ru.md) | `crystal_auction` | 2 | hard | Распределять бюджет на восемь ставок. Заполнить обе стороны, `left` и `right` | `examples/demo.py`, `examples/demo_right.py` |
| [Бомбовая арена](bomb_arena/player_guide_ru.md) | `bomb_arena` | 2–4 | hard | Разрушать ящики, уходить от цепных взрывов и выживать при сжатии арены | `examples/safe_bomber.py` |
| [Гонка за кристаллами](gem_race/player_guide_ru.md) | `gem_race` | 2 | medium | Оценка выгоды хода: сравнивайте расстояние до цели, очки за нее и близость соперника | `examples/demo.py` |
| [Гонка энергии](energy_race/player_guide_ru.md) | `energy_race` | 2 | hard | Сравнивать остаток заряда с длиной пути до станции и успевать к энергии раньше соперника | `examples/demo.py` |
| [Дуэль за территорию](territory_duel/player_guide_ru.md) | `territory_duel` | 2–4 | medium | Первыми занимать узкие проходы и искать через свою землю путь к свободным клеткам | `examples/demo.py` |
| [Дуэль защитников](defender_duel/player_guide_ru.md) | `defender_duel` | 2 | hard | Распределять деньги между башнями, доходом и отправкой отрядов сопернику | `examples/balanced.py` |
| [Дуэль коней](knight_duel/player_guide_ru.md) | `knight_duel` | 2 | medium | BFS ходами коня: список направлений отличается от обычных up/down/left/right | `examples/demo.py` |
| [Дуэль на конвейерах](conveyor_gem_duel/player_guide_ru.md) | `conveyor_gem_duel` | 2 | hard | Вычислять конец цепочки стрелок и сравнивать выигрыш от сдвигов с ценой кристалла | `examples/demo.py` |
| [Заколдованный лес](enchanted_forest/player_guide_ru.md) | `enchanted_forest` | 2–4 тройки | hard | Выбрать состав тройки, доставлять подарки, перехватывать соперников и управлять сугробами | `examples/courier.py`, `examples/scout.py`, `examples/defender.py` |
| [Захват территории](territory_capture/player_guide_ru.md) | `territory_capture` | 2–4 | hard | Замыкать области и перерезать незавершённые следы соперников | `examples/rectangles.py` |
| [Захват флага](capture_flag/player_guide_ru.md) | `capture_flag` | 2–4 | medium | Общий флаг, возврат на базу, выстрелы по носителю флага и ограниченное строительство стен | `examples/demo.py` |
| [Звезды на дороге](road_star_duel/player_guide_ru.md) | `road_star_duel` | 2 | hard | Проверять клетку до и после движения машин, учитывать выезд с другого края полосы | `examples/demo.py` |
| [Змейка мультиплеер](multiplayer_snake/player_guide_ru.md) | `multiplayer_snake` | 4 | medium | Предсказывать встречные ходы четырёх змеек и освобождение хвостов | `examples/food_chaser.py` |
| [Крестики-нолики — четыре в ряд](tic_tac_toe/player_guide_ru.md) | `tic_tac_toe` | 2 | easy | Проверка линий: ищите свой выигрышный ход, затем блокируйте выигрышный ход соперника | `examples/connect4_balanced.py` |
| [Ледяной клад](ice_treasure_duel/player_guide_ru.md) | `ice_treasure_duel` | 2 | medium | BFS по остановкам: после выбора направления персонаж скользит до препятствия, поэтому узлами удобно считать места остановки | `examples/demo.py` |
| [Монеты и ловушки](trap_coin_duel/player_guide_ru.md) | `trap_coin_duel` | 2 | medium | Оценка выгоды хода: сравнивайте расстояние до цели, очки за нее, близость соперника и будущие клетки движущихся ловушек | `examples/demo.py` |
| [Охотник и беглец](tag_arena/player_guide_ru.md) | `tag_arena` | 2 | medium | Командная стратегия: у каждой команды есть беглец для сбора звезд и охотник для поимки чужого беглеца | `examples/runner_bfs.py`, `examples/hunter_bfs.py` |
| [Планетные войны](planet_wars/player_guide_ru.md) | `planet_wars` | 2–4 | hard | Производить корабли, прогнозировать перелёты и одновременно захватывать планеты | `examples/expansion.py` |
| [Погоня за санями](sleigh_chase/player_guide_ru.md) | `sleigh_chase` | 2 тройки | medium | Первыми доставить 7 подарков или набрать больше очков за 300 ходов | `examples/elf.py`, `examples/gunner.py`, `examples/snowman.py` |
| [Танки](tanks/player_guide_ru.md) | `tanks` | 2–16 | hard | Координировать водителя и поддержку, выжить и разрушить базу DareAncient | `examples/coin_shooter.py`, `examples/support_boost.py` |
| [Яблочный рынок](apple_market/player_guide_ru.md) | `apple_market` | 2–4 | medium | Доставлять яблоки на базу, превращать их в сок и решать, когда потратить яблоко на бросок | `examples/demo.py` |

## 🧩 Одиночные задачи

| Игра | Папка | Режим | Сложность | Главная идея | Примеры |
| --- | --- | --- | --- | --- | --- |
| [Выход из лабиринта](maze_escape/player_guide_ru.md) | `maze_escape` | одиночная задача | medium | BFS или аккуратный перебор соседних клеток: сначала найдите достижимую цель, затем сделайте первый шаг по найденному пути | `examples/agent_wall_follower.py`, `examples/agent_pathfinder.py` |
| [Защита базы башнями](tower_defense/player_guide_ru.md) | `tower_defense` | одиночная задача | medium | Длинная защита базы: плотные волны, растущее здоровье врагов и выбор линии с самым опасным давлением | `examples/defender_balanced.py` |
| [Змейка](snake/player_guide_ru.md) | `snake` | одиночная задача | medium | Безопасный поиск до ближайшей еды вне тупиков: выигрывает выживший, а результат растет от количества еды | `examples/food_chaser.py` |
| [Кислородный лабиринт](oxygen_maze/player_guide_ru.md) | `oxygen_maze` | одиночная задача | hard | Поиск с ресурсом: в состоянии храните запас кислорода, батареи или топлива | `examples/bfs_oxygen.py` |
| [Классический сапер](minesweeper/player_guide_ru.md) | `minesweeper` | одиночная задача | hard | Логические правила сапера: если число уже окружено нужным количеством флагов, остальные соседние клетки безопасны | `examples/basic_solver.py` |
| [Ключи и ворота](gate_keys/player_guide_ru.md) | `gate_keys` | одиночная задача | hard | Запасать ключи и выбирать ворота для перехода через стену | `examples/bfs_gate_keys.py` |
| [Конь собирает монеты](knight_coins/player_guide_ru.md) | `knight_coins` | одиночная задача | medium | BFS ходами коня: список направлений отличается от обычных up/down/left/right | `examples/bfs_knight.py` |
| [Космический шахтер](space_miner/player_guide_ru.md) | `space_miner` | одиночная задача | hard | Поиск с ресурсом: в состоянии храните запас кислорода, батареи или топлива | `examples/bfs_miner.py` |
| [Кристальные маяки](crystal_lamps/player_guide_ru.md) | `crystal_lamps` | одиночная задача | hard | Исследование карты: выбирайте ближайшую неактивную цель, а затем пересчитывайте путь после каждого успеха | `examples/bfs_lamps.py` |
| [Курьер](courier/player_guide_ru.md) | `courier` | одиночная задача | medium | Маршрут туда и обратно: сначала дойдите до предмета, затем до базы или точки сдачи | `examples/bfs_courier.py` |
| [Лабиринт с переключателем](switch_maze/player_guide_ru.md) | `switch_maze` | одиночная задача | hard | BFS или аккуратный перебор соседних клеток: сначала найдите достижимую цель, затем сделайте первый шаг по найденному пути | `examples/bfs_switch.py` |
| [Ледяное поле](ice_slide/player_guide_ru.md) | `ice_slide` | одиночная задача | medium | BFS по остановкам: после выбора направления персонаж скользит до препятствия, поэтому узлами удобно считать места остановки | `examples/bfs_slider.py` |
| [Мигающие мосты](blinking_bridge/player_guide_ru.md) | `blinking_bridge` | одиночная задача | hard | Поиск со временем: добавьте номер хода в состояние, потому что мосты, машины или опасные клетки меняются каждый ход | `examples/time_bfs.py` |
| [Монеты вправо и вниз](coins_right_down/player_guide_ru.md) | `coins_right_down` | одиночная задача | medium | Динамическое программирование по клеткам: тупики получают плохую оценку, а достижимый путь выбирается по будущим монетам | `examples/agent_coin_collector.py` |
| [Пакмен](pacman/player_guide_ru.md) | `pacman` | одиночная задача | hard | BFS до ближайшей точки с проверкой опасности: избегайте клеток рядом с активными призраками | `examples/nearest_dot.py` |
| [Переправа с досками](river_planks/player_guide_ru.md) | `river_planks` | одиночная задача | hard | Дополнительная практика после «Ключей и ворот». Сравнивать расход досок и длину обхода | `examples/bfs_planks.py` |
| [Переход через дорогу](road_crossing/player_guide_ru.md) | `road_crossing` | одиночная задача | hard | Поиск со временем: добавьте номер хода в состояние, потому что мосты, машины или опасные клетки меняются каждый ход | `examples/time_bfs.py` |
| [Побег от воды](flood_escape/player_guide_ru.md) | `flood_escape` | одиночная задача | hard | BFS с опасностью по времени: клетка может быть безопасной сейчас, но стать опасной через несколько ходов | `examples/bfs_escape.py` |
| [Побег с конвейеров](conveyor_escape/player_guide_ru.md) | `conveyor_escape` | одиночная задача | hard | Моделирование следующего шага: после вашего хода конвейер может сдвинуть героя, это надо учитывать при выборе клетки | `examples/bfs_conveyor.py` |
| [Пожарный робот](fire_rescue/player_guide_ru.md) | `fire_rescue` | одиночная задача | hard | BFS с опасностью по времени: клетка может быть безопасной сейчас, но стать опасной через несколько ходов | `examples/bfs_firefighter.py` |
| [Портальный лабиринт](portal_escape/player_guide_ru.md) | `portal_escape` | одиночная задача | hard | BFS с порталами: при входе в портал сразу переходите в связанную клетку и продолжайте поиск | `examples/bfs_portal.py` |
| [Прыжковый лабиринт](jump_maze/player_guide_ru.md) | `jump_maze` | одиночная задача | medium | BFS по прыжкам: соседями считаются не только клетки рядом, а все разрешенные прыжки из текущей клетки | `examples/bfs_jumps.py` |
| [Робот-пылесос](robot_vacuum/player_guide_ru.md) | `robot_vacuum` | одиночная задача | hard | Поиск с ресурсом: в состоянии храните запас кислорода, батареи или топлива | `examples/bfs_cleaner.py` |
| [Садовый сборщик](garden_harvest/player_guide_ru.md) | `garden_harvest` | одиночная задача | medium | Маршрут туда и обратно: сначала дойдите до предмета, затем до базы или точки сдачи | `examples/bfs_harvester.py` |
| [Ящики на кнопки](box_buttons/player_guide_ru.md) | `box_buttons` | одиночная задача | hard | Поиск по состояниям: в состоянии храните позицию игрока и координаты всех ящиков | `examples/bfs_boxes.py` |

## Универсальный шаблон для карты

```python
DIRECTIONS = {
    "up": (0, -1),
    "right": (1, 0),
    "down": (0, 1),
    "left": (-1, 0),
}


def in_bounds(x, y, board):
    return 0 <= x < len(board) and 0 <= y < len(board[x])


def neighbors_without_walls(x, y, board):
    result = []
    for action, (dx, dy) in DIRECTIONS.items():
        nx = x + dx
        ny = y + dy
        if in_bounds(nx, ny, board) and board[nx][ny] != -1:
            result.append((action, nx, ny))
    return result
```

Этот пример отбрасывает выходы за границы и клетки со значением `-1`. Загляните в легенду конкретной игры перед выбором хода. Например, в «Монетах и ловушках» опасны также `-3` и `-4`.

Правила и переход крестиков-ноликов на четыре в ряд (пакет 2.0.0, стабильный ID `ttt_connect5_v1`): [описание и обслуживание](../docs/TIC_TAC_TOE_CONNECT4.md).
