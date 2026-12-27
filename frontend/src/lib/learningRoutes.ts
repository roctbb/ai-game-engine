// Recommendations use stable game slugs. Locally added games keep their catalog order.
type RouteStep = { label: string; hint: string; order?: number };

export const learningRoutes = new Map<string, RouteStep>([
  ['gate_keys_v1', { order: 1, label: 'Основная задача', hint: 'Научитесь учитывать запас ключей при поиске пути.' }],
  ['river_planks_v1', { order: 2, label: 'Дополнительная практика', hint: 'После «Ключей и ворот» сравните короткий путь и обход через брод.' }],
  ['oxygen_maze_v1', { order: 3, label: 'Сначала', hint: 'Найдите путь с дозаправкой. Затем выберите пылесос или шахтёра.' }],
  ['robot_vacuum_v1', { order: 4, label: 'На выбор', hint: 'После кислородного лабиринта спланируйте уборку с подзарядкой.' }],
  ['space_miner_v1', { order: 4, label: 'На выбор', hint: 'После кислородного лабиринта спланируйте сбор руды с возвратом на базу.' }],
  ['gem_race_v1', { order: 1, label: 'Базовая гонка', hint: 'Дальше выберите «Гонку энергии» или «Монеты и ловушки».' }],
  ['energy_race_v1', { order: 2, label: 'На выбор', hint: 'После гонки за кристаллами добавьте в расчёт заряд и путь до станции.' }],
  ['trap_coin_duel_v1', { order: 2, label: 'На выбор', hint: 'После гонки за кристаллами попробуйте ловушки. Их следующий ход виден на карте.' }],
  ['road_star_duel_v1', { order: 3, label: 'После «Перехода через дорогу»', hint: 'Альтернатива ловушкам. Следующую позицию машины вычисляет бот.' }],
  ['knight_duel_v1', { label: 'После задачи «Конь собирает монеты»', hint: 'Успейте к цели раньше соперника.' }],
  ['ice_treasure_duel_v1', { label: 'После «Ледяного поля»', hint: 'Сравните, кто первым доскользит до клада.' }],
  ['conveyor_gem_duel_v1', { label: 'После «Побега с конвейеров»', hint: 'Учтите, где закончит ход соперник.' }],
  ['multiplayer_snake_v1', { label: 'После «Змейки»', hint: 'Оставьте место для манёвра среди четырёх змеек.' }],
  ['defender_duel_v1', { label: 'После «Защиты базы башнями»', hint: 'Разделите бюджет между обороной и атакой.' }],
  ['territory_capture_v1', { label: 'После «Дуэли за территорию»', hint: 'Попробуйте перерезать след и отнять занятую область.' }],
]);

export function routeOrder(a: { slug: string }, b: { slug: string }): number {
  return (learningRoutes.get(a.slug)?.order ?? 100) - (learningRoutes.get(b.slug)?.order ?? 100);
}
