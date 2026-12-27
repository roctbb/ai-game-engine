import type { Point, Turn } from './runChecks';
import { coords, diagnose, same } from './replay';

type Unit = {
  role: string;
  gifts: number;
  capacity: number;
  team_id: string;
  snow: number;
  frozen: number;
  immune: number;
  under: string;
};
type Input = {
  players?: Record<string, Unit>;
  drift_turns?: Record<string, number>;
  bases?: Record<string, string>;
  covered?: Record<string, Point>;
  frozen?: string[];
  enemy_has_gift?: boolean;
  priority?: boolean;
  snow?: number;
  ammo?: number;
  wind?: string;
  moves?: Record<string, Point>;
  has_gift?: boolean;
  actions?: string[];
};

const vectors: Record<string, Point> = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
const coordKey = (p: Point) => '(' + p.join(', ') + ')';
export function inspect(turn: Turn, p: Point, before: boolean, forest: boolean) {
  const prior = before || !turn.after;
  const board = prior ? turn.before : turn.after!;
  const [x, y] = p,
    cell = board[x]?.[y];
  const input = (prior ? (turn.input ?? turn.state) : (turn.post ?? {})) as Input;
  const q = coordKey(p);
  const unit = input.players?.[q];
  const lines = ['field[' + x + '][' + y + '] == "' + cell + '"'];
  const symbols = [cell];
  for (const [symbol, position] of Object.entries(input.covered ?? {})) {
    if (!same(position, p)) continue;
    symbols.push(symbol);
    lines.push('state["covered"]["' + symbol + '"] = ' + q);
  }
  for (const symbol of symbols) {
    if (input.frozen?.includes(symbol)) lines.push(symbol + ' · заморожен');
    if ((symbol === 'E' && input.has_gift) || (symbol === 'e' && input.enemy_has_gift))
      lines.push(symbol + ' · несёт подарок');
  }
  if (unit) {
    lines.push('state["players"][' + q + ']');
    for (const [k, v] of Object.entries(unit)) lines.push(k + ' = ' + JSON.stringify(v));
  }
  if (input.bases?.[q]) lines.push('state["bases"][' + q + '] = "' + input.bases[q] + '"');
  if (input.drift_turns?.[q]) lines.push('state["drift_turns"][' + q + '] = ' + input.drift_turns[q]);
  for (const [key, v] of Object.entries(input.moves ?? {})) {
    if (same(v, p)) lines.push('state["moves"]["' + key + '"] = ' + q);
  }
  const names: Record<string, string> = forest
    ? {
        '.': 'Свободно',
        '#': 'Дерево',
        '*': 'Подарок',
        b: 'База',
        H: 'Домик',
        T: 'Ёлка',
        D: 'Олень',
        E: 'Эльф',
        G: 'Гринч',
      }
    : {
        '.': 'Свободно',
        T: 'Дерево',
        '~': 'Лёд',
        '@': 'Сани',
        B: 'Занятая ячейка',
        b: 'Доставка соперника',
        W: 'Блок',
        w: 'Блок соперника',
        P: 'Подарок',
        p: 'Подарок на чужом берегу',
        E: 'Эльф',
        S: 'Снеговик',
        G: 'Гринч',
        e: 'Чужой эльф',
        s: 'Чужой снеговик',
        g: 'Чужой Гринч',
      };
  return { title: forest && /^[123]$/.test(cell) ? 'Сугроб · слоёв ' + cell : (names[cell] ?? cell), lines };
}

export interface Finding {
  at: number;
  text: string;
}

export function findings(turns: Turn[], forest: boolean): Finding[] {
  const list: Finding[] = [];
  if (!turns.length) return list;
  const stats = diagnose(turns),
    last = turns[turns.length - 1];
  if (last.error) list.push({ at: turns.length - 1, text: last.error.message.slice(0, 160) });
  if (stats.loop)
    list.push({
      at: stats.loop.first,
      text:
        'Возможный цикл на ходах ' +
        (stats.loop.first + 1) +
        '–' +
        (stats.loop.last + 1) +
        '. Повторов маршрута — ' +
        stats.loop.laps +
        '.',
    });
  const groups = new Map<string, { at: number; count: number }>();
  let wait = 0;
  for (let i = turns.length - 1; i >= 0 && !turns[i].automatic && turns[i].command === 'stay'; i--) wait++;
  if (!last.won && wait >= 3)
    list.push({
      at: turns.length - wait,
      text: 'Бот несколько раз подряд вернул stay (всего ' + wait + '). Проверьте условие ожидания.',
    });
  let full = 0,
    shortest = Infinity;
  for (const [at, t] of turns.entries()) {
    if (!t.command || t.automatic) continue;
    const input = (t.input ?? t.state) as Input;
    const me = input.players?.[coordKey(t.start)];
    if (me && me.capacity && me.gifts === me.capacity && t.end && !t.points) {
      const distance = Math.max(0, t.end[0] - 3, 1 - t.end[0]) + Math.max(0, t.end[1] - 3, 1 - t.end[1]);
      if (distance < shortest) {
        shortest = distance;
        full = 0;
      } else if (++full === 5)
        list.push({ at: at - 4, text: 'Рюкзак полон. За 5 ходов герой не приблизился к своей базе.' });
    } else {
      full = 0;
      shortest = Infinity;
    }
    const cmd = t.command;
    const delta = vectors[cmd.replace(/^build_/, '')];
    let reason = '';
    if (cmd.startsWith('shoot') && (me?.snow ?? input.ammo) === 0) reason = 'Запас снежков пуст.';
    else if (cmd === 'push' && input.snow === 0) reason = 'Для толчка нужна единица снега. Сейчас в запасе 0.';
    else if (cmd.startsWith('repair') && (input.snow ?? 5) < 5) reason = 'Для ремонта нужны 5 единиц снега.';
    else if (delta && !t.available) {
      const p: Point = [t.start[0] + delta[0], t.start[1] + delta[1]];
      const symbol = t.before[p[0]]?.[p[1]];
      if (symbol === undefined) reason = 'За этой клеткой край карты.';
      else if (symbol === (forest ? '#' : 'T')) reason = 'В ' + coords(p) + ' дерево ' + symbol + '.';
      else if (!forest && symbol === 'B') reason = 'В ' + coords(p) + ' уже есть коробка B.';
      else if (forest && cmd.startsWith('build') && input.bases?.[coordKey(p)])
        reason = 'В ' + coords(p) + ' база. Здесь нельзя ставить сугроб.';
      else if (
        input.wind &&
        input.priority !== undefined &&
        (cmd === 'up' || cmd === 'down') &&
        input.wind !== cmd
      )
        reason = 'Против порыва ветра идти нельзя.';
    }
    if (!reason && t.available === false) reason = t.note ?? 'Действие недоступно.';
    if (!reason) continue;
    const key = cmd + ' · ' + reason;
    const entry = groups.get(key) ?? { at, count: 0 };
    entry.count++;
    groups.set(key, entry);
  }
  for (const [text, { at, count }] of [...groups].sort((a, b) => b[1].count - a[1].count).slice(0, 3))
    list.push({ at, text: (count > 1 ? count + ' × ' : '') + text });
  if (last.won && last.scenario?.shortest && turns.length > last.scenario.shortest)
    list.push({
      at: 0,
      text: 'Использовано ходов — ' + turns.length + '. Кратчайший путь — ' + last.scenario.shortest + '.',
    });
  return list;
}
